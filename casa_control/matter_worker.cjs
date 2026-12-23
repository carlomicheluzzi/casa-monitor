/* Persistent Matter bridge. JSON lines only; credentials never leave the process. */
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');
const {createRequire} = require('node:module');
const root = path.resolve(__dirname, '..');
const standalonePackage = path.join(root, '.local/casa-control/matter/package.json');
const dependencyRoot = process.env.CASA_MATTER_PACKAGE || (fs.existsSync(standalonePackage) ? standalonePackage : path.join(root, '.local/tado-tools/package.json'));
const deps = createRequire(dependencyRoot);
const {Environment, Logger, LogLevel} = deps('@matter/main');
const {PowerSourceCluster, BasicInformationCluster, ThermostatCluster, RelativeHumidityMeasurementCluster} = deps('@matter/main/clusters');
const {CommissioningController} = deps('@project-chip/matter.js');
process.umask(0o077);
Logger.defaultLogLevel = LogLevel.FATAL;
const env = Environment.default;
env.vars.set('storage.path', path.join(root, '.local/tado/storage'));
const controller = new CommissioningController({environment:{environment:env,id:'casa-monitor-tado'},
  adminFabricLabel:'CasaMonitor Mac', autoConnect:false, autoSubscribe:false});
const labels = JSON.parse(fs.readFileSync(path.join(root,'.local/tado/device-labels.json'),'utf8')).nodes;
const emit = value => process.stdout.write(JSON.stringify(value)+'\n');
const sleep = ms => new Promise(r=>setTimeout(r,ms));
const locks = new Map();
const verified = new Map();
let closing = false;
async function exclusive(id, fn) {
  const previous = locks.get(id) || Promise.resolve();
  const next = previous.catch(()=>{}).then(fn);
  locks.set(id,next);
  return next;
}
async function get(client, attr) {
  const method = client?.[`get${attr}Attribute`];
  return typeof method === 'function' ? method.call(client,true) : undefined;
}
async function prepare(id) {
  const native = controller.getCommissionedNodes().find(n=>String(n)===id);
  if (native === undefined || !labels[id]) throw Error('Nodo non associato');
  const node = await controller.getNode(native);
  if (!node.isConnected) node.connect();
  const until=Date.now()+60000;
  while(!(node.isConnected && node.remoteInitializationDone) && Date.now()<until) await sleep(250);
  if(!node.isConnected || !node.remoteInitializationDone) throw Error('Nodo non raggiungibile');
  const serial=await get(node.getRootClusterClient(BasicInformationCluster),'SerialNumber');
  if(serial!==labels[id].serial_number) throw Error('Seriale inatteso');
  const thermostat=node.getDeviceById(1)?.getClusterClient(ThermostatCluster);
  if(!thermostat) throw Error('Termostato non disponibile');
  verified.set(id,{node,thermostat,serial});
  return verified.get(id);
}
// Read only supported power attributes. A failed battery read never invalidates temperature.
const batteryCache = new Map();
async function valveBatteryReading(id,node) {
  if(!labels[id]?.serial_number?.startsWith('VA'))return {};
  const cached=batteryCache.get(id);
  if(cached && Date.now()<cached.until)return cached.state;
  const state={battery_level:null,battery_percent:null};
  let power;
  try { power=node.getRootClusterClient(PowerSourceCluster); } catch { return state; }
  try {
    if(power?.isAttributeSupportedByName('batChargeLevel')){
      const raw=await get(power,'BatChargeLevel');
      if(Number.isInteger(raw))state.battery_level=['ok','warning','critical'][raw]??null;
    }
  } catch {}
  try {
    if(power?.isAttributeSupportedByName('batPercentRemaining')){
      const raw=await get(power,'BatPercentRemaining');
      if(Number.isInteger(raw)&&raw>=0&&raw<=200)state.battery_percent=raw/2;
    }
  } catch {}
  if(state.battery_level!==null||state.battery_percent!==null){
    batteryCache.set(id,{state,until:Date.now()+15*60*1000});
  }
  return state;
}
async function reading(id,refreshBattery=false) {
  const {node,thermostat}=await prepare(id);
  const temperature=await get(thermostat,'LocalTemperature');
  const target=await get(thermostat,'OccupiedHeatingSetpoint');
  const mode=await get(thermostat,'SystemMode');
  let humidity;
  try { humidity=await get(node.getDeviceById(2)?.getClusterClient(RelativeHumidityMeasurementCluster),'MeasuredValue'); } catch {}
  if(typeof temperature!=='number') throw Error('Temperatura non disponibile');
  const state={temperature_c:temperature/100, setpoint_c:typeof target==='number'?target/100:null,
    mode:mode===0?'off':mode===4?'heat':'other', humidity_percent:typeof humidity==='number'?humidity/100:null};
  if(refreshBattery)Object.assign(state,await valveBatteryReading(id,node));
  else if(batteryCache.get(id)?.until>Date.now())Object.assign(state,batteryCache.get(id).state);
  emit({type:'reading',node_id:id,state});
  return state;
}
async function poll(id) {
  while(!closing) {
    try { await exclusive(id,()=>reading(id,true)); }
    catch { batteryCache.delete(id); emit({type:'offline',node_id:id}); }
    await sleep(60000);
  }
}
async function command(msg) {
  const {node_id:id,action,value,serial}=msg;
  if(!labels[id] || labels[id].serial_number!==serial) throw Error('Dispositivo non riconosciuto');
  const {thermostat}=await prepare(id);
  if(action==='setpoint' && typeof value==='number' && Number.isFinite(value) && value>=5 && value<=30 && Number.isInteger(value*2)) {
    const min=await get(thermostat,'MinHeatSetpointLimit');
    const max=await get(thermostat,'MaxHeatSetpointLimit');
    if((typeof min==='number' && value*100<min)||(typeof max==='number' && value*100>max)) throw Error('Temperatura fuori dai limiti del dispositivo');
    await thermostat.setOccupiedHeatingSetpointAttribute(Math.round(value*100));
  } else if(action==='mode' && ['heat','off'].includes(value)) {
    await thermostat.setSystemModeAttribute(value==='heat'?4:0);
  } else throw Error('Comando non consentito');
  const state=await reading(id);
  if((action==='setpoint' && state.setpoint_c!==value)||(action==='mode' && state.mode!==value)) throw Error('Stato richiesto non confermato');
}
async function firmware(msg) {
  const id=msg.node_id;
  if(!labels[id]||labels[id].serial_number!==msg.serial)throw Error('Dispositivo non riconosciuto');
  const {node}=await prepare(id),basic=node.getRootClusterClient(BasicInformationCluster);
  let value=await get(basic,'SoftwareVersionString');
  if(!value)value=await get(basic,'SoftwareVersion');
  if(!['string','number'].includes(typeof value))throw Error('Versione non disponibile');
  return String(value).slice(0,100);
}
async function main(){
  await controller.start();
  emit({type:'ready'});
  for(const id of Object.keys(labels)) poll(id);
  const lines=readline.createInterface({input:process.stdin});
  lines.on('line',line=>{
    let msg; try {msg=JSON.parse(line);} catch{return;}
    exclusive(msg.node_id,()=>msg.action==='firmware'?firmware(msg):command(msg)).then(value=>emit({type:'reply',request_id:msg.request_id,ok:true,...(msg.action==='firmware'?{firmware:value}:{})}))
      .catch(()=>emit({type:'reply',request_id:msg.request_id,ok:false,message:'Comando Matter non confermato. Controlla il dispositivo prima di riprovare.'}));
  });
  lines.on('close',shutdown);
}
async function shutdown(){closing=true;await controller.close().catch(()=>{});process.exit(0);}
process.on('SIGTERM',shutdown);process.on('SIGINT',shutdown);
main().catch(()=>{emit({type:'fatal'});process.exit(1);});
