'use strict';
let ambientRendered='',ambientFailure=false;
function weatherGraphic(type='cloud',day=true){
const sun='<circle cx="48" cy="48" r="17" fill="#ffd077"/><g stroke="#ffd077" stroke-width="4" stroke-linecap="round"><path d="M48 13v9m0 52v9M13 48h9m52 0h9M23 23l7 7m36 36 7 7M23 73l7-7m36-36 7-7"/></g>';
const cloud='<path d="M25 67a17 17 0 0 1-3-34 25 25 0 0 1 47-3 19 19 0 0 1 3 37Z" fill="#c4d2e0"/>';
const rain='<path d="m32 77-4 9m22-9-4 9m22-9-4 9" stroke="#69b5ff" stroke-width="4" stroke-linecap="round"/>';
let body=cloud;
if(type==='sun')body=day?sun:'<path d="M68 19a31 31 0 1 0 9 48A29 29 0 0 1 68 19Z" fill="#e6edf5"/>';
if(type==='partly')body='<g transform="translate(-5 -10) scale(.8)">'+sun+'</g>'+cloud;
if(type==='rain'||type==='sleet')body=cloud+rain;
if(type==='snow')body=cloud+'<g fill="#d5e7fa"><circle cx="30" cy="80" r="3"/><circle cx="49" cy="87" r="3"/><circle cx="69" cy="79" r="3"/></g>';
if(type==='fog')body=cloud+'<path d="M20 78h57M28 87h44" stroke="#8d9bab" stroke-width="3" stroke-linecap="round"/>';
if(type==='storm')body=cloud+'<path d="m50 65-10 15h10l-6 15 21-23H53l8-7Z" fill="#ffd077"/>';
return `<svg viewBox="0 0 100 100" class="weather-graphic" aria-hidden="true">${body}</svg>`;
}
function moonGraphic(moon,small=false){const fraction=Math.min(1,Math.max(0,Number(moon?.fraction)||0)),rx=(Math.abs(1-2*fraction)*80).toFixed(4),sweep=fraction<.5?0:1;const path=`M0 -80 A80 80 0 0 1 0 80 A${rx} 80 0 0 ${sweep} 0 -80Z`;return `<svg viewBox="-95 -95 190 190" class="moon-graphic ${small?'mini-moon':''}" aria-hidden="true"><circle r="80" fill="#17212d" stroke="#536273" stroke-width=".8"/><g transform="scale(${moon?.waxing===false?-1:1} 1)"><path d="${path}" fill="#e4e9ef"/></g><g fill="none" stroke="#7790aa" stroke-width="1" opacity=".23"><circle cx="-28" cy="-20" r="13"/><circle cx="30" cy="27" r="19"/><circle cx="-14" cy="40" r="8"/><circle cx="24" cy="-42" r="7"/></g></svg>`;}
function romeTime(date){return date.toLocaleTimeString('it-IT',{timeZone:'Europe/Rome',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});}
const defaultStandbySchedule = {start:'00:00',end:'06:00'};
function inQuietStandby(clock, {start,end}){
  return start < end ? clock >= start && clock < end : clock >= start || clock < end;
}
function easterSunday(year){
  // Oudin's Gregorian calculation: https://aa.usno.navy.mil/faq/easter
  const divide=(value,divisor)=>Math.trunc(value/divisor);
  const century=divide(year,100),goldenNumber=year%19;
  const correction=divide(century-17,25);
  const epact=(century-divide(century,4)-divide(century-correction,3)+19*goldenNumber+15)%30;
  const adjusted=epact-divide(epact,28)*(1-divide(epact,28)*divide(29,epact+1)*divide(21-goldenNumber,11));
  const weekday=(year+divide(year,4)+adjusted+2-century+divide(century,4))%7;
  const offset=adjusted-weekday;
  const month=3+divide(offset+40,44);
  return Date.UTC(year,month-1,offset+28-31*divide(month,4));
}
function ambientSeason(dateKey){
  const [year,month,day]=dateKey.split('-').map(Number);
  if((month===12&&day===31)||(month===1&&day<=2))return 'new-year';
  if(month===12)return 'christmas';
  if(month===8&&day>=14&&day<=16)return 'ferragosto';
  if(month===3||month===4){
    const daysFromEaster=(Date.UTC(year,month-1,day)-easterSunday(year))/86400000;
    if(Math.abs(daysFromEaster)<=1)return 'easter';
  }
  return '';
}
function renderAmbientSeason(season){
  const layer=$('.ambient-season');
  if(layer.dataset.season===season)return;
  layer.dataset.season=season;
  const decorations={
    christmas:'<div class="season-hangers"><i></i><i></i><i></i></div><i class="season-tree left"></i><i class="season-tree right"></i>',
    'new-year':'<i class="season-firework left"></i><i class="season-firework middle"></i><i class="season-firework right"></i>',
    easter:'<div class="season-eggs left"><i></i><i></i><i></i></div><div class="season-eggs right"><i></i><i></i><i></i></div>',
    ferragosto:'<i class="season-sun"></i><i class="season-waves"></i>',
  };
  const snow=season==='christmas'?Array.from({length:34},(_,index)=>{
    const duration=12+Math.random()*15;
    const size=index%5===0?8+Math.random()*5:2+Math.random()*3;
    return `<i class="season-snow" style="--x:${(Math.random()*100).toFixed(2)}%;--size:${size.toFixed(1)}px;--drift:${(Math.random()*90-45).toFixed(1)}px;--duration:${duration.toFixed(2)}s;--delay:${(-Math.random()*duration).toFixed(2)}s">${index%5===0?'❄':''}</i>`;
  }).join(''):'';
  layer.innerHTML=(decorations[season]||'')+snow;
}
function ambientNumber(n,precision=0){return fmt(Number.isFinite(n)&&Math.abs(n)<.5?0:n,precision);}
function ambientNotices(now){
  if(ambientFailure)return '';
  const notices=[];
  if(S?.energy?.status==='warning'){
    notices.push(['energy','Consumi vicini al limite']);
  }
  const until=S?.tado_actions?.boost_until;
  if(Number.isFinite(until)&&until>now.getTime()/1000){
    notices.push(['flame','Riscaldamento rapido',`Dal pannello · fino alle ${romeTime(new Date(until*1000))}`]);
  }
  const lights=(S?.departure?.lights||[]).filter(light=>light.status==='on').length;
  if(lights){
    notices.push(['bulb',lights===1?'1 luce accesa':`${lights} luci accese`]);
  }
  return notices.length?`<ul class="ambient-notices" aria-label="Stato della casa">${notices.map(([mark,label,detail])=>
    `<li class="ambient-notice ${mark}">${icon(mark)}<span>${esc(label)}${detail?`<small>${esc(detail)}</small>`:''}</span></li>`
  ).join('')}</ul>`:'';
}
function renderAmbient(force=false){
if(!sleeping&&!force)return;
const now=new Date(),clock=romeTime(now),standby=$('#standby');
if(inQuietStandby(clock,S?.standby_schedule||defaultStandbySchedule)){
  const key='quiet:'+clock;
  if(key===ambientRendered&&!force)return;
  ambientRendered=key;
  standby.dataset.mode='quiet';
  renderAmbientSeason('');
  $('.ambient-screen').innerHTML=`<time class="sleep-time" datetime="${clock}">${clock}</time><p class="sleep-hint">Tocca per riattivare</p>`;
  return;
}
standby.dataset.mode='weather';
const date=now.toLocaleDateString('it-IT',{timeZone:'Europe/Rome',weekday:'long',day:'numeric',month:'long'}),a=S?.ambient,weather=a?.weather||{},moon=a?.moon;
const elapsed=Number.isFinite(weather.fetched_at)?Date.now()/1000-weather.fetched_at:Infinity,usable=elapsed>=0&&elapsed<=86400,current=usable&&weather.current&&Math.abs(Date.now()/1000-weather.current.at)<=7200?weather.current:null,todayKey=now.toLocaleDateString('en-CA',{timeZone:'Europe/Rome'}),today=usable&&weather.today?.date===todayKey?weather.today:null,days=usable?(weather.forecast||[]).filter(d=>d.date>todayKey).slice(0,3):[];
renderAmbientSeason(ambientSeason(todayKey));
const fresh=!ambientFailure&&weather.status==='fresh'&&elapsed<=5400&&!!current;
const notices=ambientNotices(now);
const key=JSON.stringify([date,clock,moon?.index,moon?.illumination_percent,weather.fetched_at,weather.status,current?.at,today?.date,days,fresh,notices]);if(key===ambientRendered&&!force)return;ambientRendered=key;
const condition=current||today,updated=Number.isFinite(weather.fetched_at)?new Date(weather.fetched_at*1000).toLocaleString('it-IT',{timeZone:'Europe/Rome',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):null;
const status=fresh?`Aggiornato ${updated}`:usable&&updated?`Dati salvati · ${updated}`:weather.status==='waiting'?'Caricamento delle previsioni…':'Meteo non disponibile · in attesa di Internet';
const cycle=[{fraction:0,waxing:true},{fraction:.5,waxing:true},{fraction:1,waxing:true},{fraction:.5,waxing:false}];
$('.ambient-screen').innerHTML=`<div class="ambient-top"><span class="ambient-date">${date}</span><span class="ambient-label">BOLZANO · EUROPE/ROME</span></div><div class="ambient-main"><div class="ambient-lunar"><time class="sleep-time">${clock}</time><span class="ambient-moon-label">LA LUNA OGGI</span>${moonGraphic(moon)}<h2>${esc(moon?.name||'Fase lunare in aggiornamento')}</h2><p>${moon?`${moon.illumination_percent}% illuminata · calcolo locale`:'Disponibile con il servizio locale'}</p><div class="moon-cycle" aria-hidden="true">${cycle.map(m=>moonGraphic(m,true)).join('')}</div></div><div class="ambient-weather"><div class="ambient-place"><h1>Bolzano</h1><span class="ambient-status ${fresh?'':'cached'}">${esc(status)}</span></div><div class="ambient-temperature">${weatherGraphic(condition?.icon||'cloud',current?.is_day??true)}<div><strong>${ambientNumber(current?.temperature_c,0)}<span>°C</span></strong><small>${current?'Temperatura prevista ora':'Temperatura attuale non disponibile'}</small></div></div><h2 class="ambient-condition">${esc(condition?.description||'Previsioni in aggiornamento')}</h2><div class="ambient-minmax"><span>Min <strong>${ambientNumber(today?.min_c,0)}°</strong></span><span>Max <strong>${ambientNumber(today?.max_c,0)}°</strong></span></div><div class="ambient-metrics"><span>Pioggia max <strong>${ambientNumber(today?.rain_percent,0)}%</strong></span><span>Vento <strong>${ambientNumber(current?.wind_kmh,0)} km/h</strong></span><span>Umidità <strong>${ambientNumber(current?.humidity_percent,0)}%</strong></span></div><div class="ambient-forecast">${days.length?days.map(d=>`<div class="ambient-day"><span>${new Date(d.date+'T12:00:00+01:00').toLocaleDateString('it-IT',{timeZone:'Europe/Rome',weekday:'short',day:'numeric'})}</span>${weatherGraphic(d.icon)}<strong>${ambientNumber(d.max_c,0)}° <small>${ambientNumber(d.min_c,0)}°</small></strong><small>${esc(d.description)}</small><span class="forecast-rain">Pioggia ${ambientNumber(d.rain_percent,0)}%</span></div>`).join(''):'<p class="ambient-empty">Le previsioni compariranno quando sarà disponibile Internet.<br>Ora e luna restano visibili.</p>'}</div></div></div><div class="ambient-tail">${notices}<div class="ambient-bottom"><span class="sleep-hint">Tocca per tornare alla casa</span><span class="ambient-source">Previsioni rielaborate da <a href="https://open-meteo.com/" target="_blank" rel="noopener noreferrer">Open-Meteo</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a></span></div></div>`;
}

function operationDate(at){return Number.isFinite(at)?new Date(at*1000).toLocaleString('it-IT',{timeZone:'Europe/Rome',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}):'Non ancora disponibile';}
function departureGroups(d){
  const lightState={on:'Accesa',off:'Spenta',unknown:'Da verificare'};
  const shutterState={stopped:'Ferma',up:'In salita',down:'In discesa',unknown:'Da verificare'};
  const boilers=S.devices.filter(x=>x.boiler_control).sort((a,b)=>a.name.localeCompare(b.name,'it'));
  const count=(items,status)=>items.filter(x=>x.status===status).length;
  return [
    {id:'lights',title:'Luci',icon:'bulb',action:'Spegni',scene:'lights-off',
      summary:`${count(d.lights,'on')} accese · ${count(d.lights,'off')} spente${count(d.lights,'unknown')?` · ${count(d.lights,'unknown')} da verificare`:''}`,
      rows:['on','unknown','off'].flatMap(status=>d.lights.filter(x=>x.status===status)
        .map(x=>({...x,label:lightState[status],tone:status==='on'?'online':status==='unknown'?'warning':''})))},
    {id:'climate',title:'Riscaldamento',icon:'temp',action:'Antigelo',scene:'frost',
      summary:`${count(d.climate,'heat')} sopra l’antigelo${count(d.climate,'unknown')?` · ${count(d.climate,'unknown')} da verificare`:''}`,
      rows:d.climate.map(x=>({...x,label:x.status==='unknown'?'Da verificare':x.status==='off'?'Spento':x.status==='frost'?'Antigelo':fmt(x.target_c)+' °C',
        tone:x.status==='unknown'?'warning':x.status==='heat'?'online':''}))},
    {id:'boilers',title:'Boiler',icon:'plug',action:'Spegni',scene:'boilers-off',summary:'',
      rows:boilers.map(x=>{
        const on=x.available?x.state.relay_on:null;
        return {...x,label:on===true?'Acceso':on===false?'Spento':'Da verificare',tone:on===true?'online':on===false?'':'warning'};
      })},
    {id:'shutters',title:'Tapparelle',icon:'blinds',action:'Abbassa',scene:'shutters-down',
      summary:'Stato del movimento',
      rows:d.shutters.map(x=>({...x,label:shutterState[x.status],tone:x.status==='stopped'?'':x.status==='unknown'?'warning':'online'}))},
  ];
}
function departureRow(x){
  const name=esc(x.name),room=esc(roomName(x.room));
  return `<div class="departure-row"><div class="departure-device">
    <strong title="${name}">${name}</strong><small>${room}</small></div>
    <span class="pill ${x.tone}">${esc(x.label)}</span></div>`;
}
function departureView(){
  const d=S.departure||{lights:[],climate:[],shutters:[],unconfirmed:[]};
  const cards=departureGroups(d).map(g=>{
    const limit=g.id==='lights'||g.id==='climate'?14:6;
    return `<section class="panel departure-card" aria-label="${g.title}">
      <div class="compact-card-heading">
        <div>${icon(g.icon)}<h2>${g.title}</h2></div>
        <div class="compact-actions">
          ${g.rows.length>limit?`<button class="btn" data-departure-group="${g.id}" aria-label="Elenco completo: ${g.title}">Tutte (${g.rows.length})</button>`:''}
          ${g.rows.length?`<button class="btn" data-scene="${g.scene}" aria-label="${g.action} · ${g.title}, anteprima" ${d.active?'disabled':''}>${g.action}</button>`:''}
        </div>
      </div>
      ${g.summary?`<p class="compact-note">${g.summary}</p>`:''}
      <div class="departure-rows">${g.rows.slice(0,limit).map(departureRow).join('')||'<p class="compact-note">Nessun dispositivo associato</p>'}</div>
    </section>`;
  }).join('');
  return `<div class="departure-grid">${cards}</div>`;
}
function openDepartureDetails(groupId){
  const d=S.departure;
  if(!d)return;
  if(!groupId){
    return modal('Ultima uscita',operationDate(d.last_leave_at),`<div class="scene-preview">${d.unconfirmed.map(x=>
      `<div class="review-row"><strong>${esc(x.name)}</strong><small>${esc(x.message||'Comando non confermato')}</small></div>`).join('')}</div>`);
  }
  const group=departureGroups(d).find(g=>g.id===groupId);
  if(group)modal(group.title,group.summary,`<div class="scene-preview departure-detail">${group.rows.map(departureRow).join('')}</div>`);
}

function insightsView(){const i=S.insights;if(!i)return '';const labels={learning:'Apprendimento',normal:'Nella norma',observing:'In osservazione',alert:'Consumo insolito',unknown:'Dati incompleti',disabled:'Avvisi disattivati'};return `<section class="panel insights-panel"><div class="section-heading"><div><h2>Consumi insoliti</h2><p>Confronto per zona con le abitudini alla stessa ora.</p></div><button class="btn" data-action="insights-settings">Impostazioni</button></div><div class="review-summary">${i.zones.map(z=>`<div class="insight-zone"><div class="section-heading"><h3>Zona ${z.zone}</h3><span class="pill ${['alert','observing','unknown'].includes(z.status)?'warning':z.status==='normal'?'online':''}">${labels[z.status]}</span></div><div class="number">${watt(z.watts)}</div><p>${z.baseline_w===null?`${z.reference_days}/5 giorni confrontabili a quest’ora`:`Consumo abituale ${watt(z.baseline_w)} · soglia ${watt(z.threshold_w)}`}</p></div>`).join('')}</div><p class="dialog-note">${esc(i.note)} La segnalazione richiede almeno ${i.settings.duration_minutes} minuti consecutivi sopra soglia.</p>${i.alerts.length?`<details><summary>Ultime segnalazioni (${i.alerts.length})</summary>${i.alerts.map(a=>`<div class="review-row"><span>Zona ${a.zone} · ${operationDate(a.at)}</span><small>${watt(a.watts)} · ${a.cleared_at?'Rientrato '+operationDate(a.cleared_at):'Da verificare'}</small></div>`).join('')}</details>`:''}</section>`;}
function insightsSettings(){const s=S.insights.settings;modal('Avvisi sui consumi','Confronto con almeno cinque giorni alla stessa ora. Nessun dispositivo viene spento.',`<form data-form="insights"><label class="field">Avvisi<select name="enabled"><option value="true" ${s.enabled?'selected':''}>Attivi</option><option value="false" ${!s.enabled?'selected':''}>Disattivati</option></select></label><label class="field">Moltiplicatore del consumo abituale<input name="ratio" type="number" min="1.5" max="10" step="0.1" value="${s.ratio}" required></label><label class="field">Scarto minimo sopra il consumo abituale (W)<input name="extra_w" type="number" min="100" max="5000" step="1" value="${s.extra_w}" required></label><label class="field">Durata consecutiva sopra soglia (minuti)<input name="duration_minutes" type="number" min="5" max="120" step="1" value="${s.duration_minutes}" required></label><p class="dialog-note">La soglia è il maggiore fra consumo abituale × moltiplicatore e consumo abituale + scarto minimo.</p><div class="form-actions"><button class="btn primary" type="submit">Salva avvisi</button></div></form>`);}
function maintenanceView(){const m=S.maintenance||{},b=m.backup||{},r=m.remote||{};return `<h2>Backup e manutenzione</h2><p>Copie cifrate sul tuo Mac e collegamento privato Tailscale.</p><section class="panel"><div class="section-heading"><h3>Backup di Casa Control</h3><span class="pill ${b.last_mac_copy_at&&!b.pending_mac&&!['error','full'].includes(b.phase)&&Date.now()/1000-b.last_mac_copy_at<259200?'online':'warning'}">${!b.enabled?'Da configurare':['error','full'].includes(b.phase)?'Backup da verificare':b.pending_mac?'Copia sul Mac in attesa':!b.last_mac_copy_at?'Prima copia in attesa':Date.now()/1000-b.last_mac_copy_at>=259200?'Copia esterna da aggiornare':'Configurato'}</span></div><div class="details-grid">${[['Ultimo backup sulla SD',operationDate(b.last_backup_at)],['Ultima copia sul Mac',operationDate(b.last_mac_copy_at)],['Verifica dei file e dello storico',operationDate(b.last_verified_at)],['Copie in attesa del Mac',String(b.pending_mac||0)]].map(([k,v])=>`<div class="detail-item"><small>${k}</small><strong>${esc(v)}</strong></div>`).join('')}</div><p>${esc(b.message||'Il backup richiede una prima configurazione sul Raspberry e sul Mac.')}</p><button class="btn" data-action="backup-now" ${!b.enabled?'disabled':''}>Prepara un backup</button><p class="dialog-note">Una copia al giorno, con ritentativi automatici. Il Mac scarica le copie ogni ora quando è acceso e Tailscale è collegato. Durante lo snapshot il servizio viene brevemente sospeso, dopo aver verificato tapparelle ferme e comandi completati.</p></section><section class="panel"><div class="section-heading"><h3>Accesso privato</h3><span class="pill ${r.status==='online'?'online':'warning'}">${r.status==='online'?'Tailscale collegato':r.status==='waiting'?'Verifica in corso':'Collegamento da verificare'}</span></div><p>${r.ipv4?'Indirizzo privato del pannello: '+esc(r.ipv4):'Indirizzo privato non disponibile.'}</p><p class="dialog-note">La manutenzione usa SSH sulla rete Tailscale. L’interfaccia di casa resta accessibile solo dal Raspberry o tramite un tunnel autorizzato.</p></section><div class="alert">La chiave per aprire i backup rimane sul Mac. Il ripristino degli abbinamenti Matter richiede una verifica guidata: nessuna copia precedente viene ripristinata automaticamente.</div>`;}
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b||b.disabled)return;if(b.dataset.action==='insights-settings')return insightsSettings();if(b.dataset.action==='departure')return navigate('departure');if(b.dataset.action==='backup-now'){b.disabled=true;try{const r=await api('maintenance/backup',{});toast(r.message);}catch(err){toast(err.message);}finally{b.disabled=false;}}});

const applianceStates = {
  OFF:'Spento', IDLE:'In attesa', RUNNING:'Ciclo in corso', PAUSED:'In pausa',
  END_OF_CYCLE:'Ciclo terminato', READY_TO_START:'Pronto', DELAYED_START:'Partenza programmata',
  ACTION_REQUIRED:'Intervento richiesto', ERROR:'Errore', ABORTING:'Interruzione in corso',
};

function details(items) {
  return `<div class="details-grid">${items.map(([name,value]) =>
    `<div class="detail-item"><small>${esc(name)}</small><strong>${esc(value ?? '—')}</strong></div>`).join('')}</div>`;
}

function applianceCard(a) {
  const title = `<div><small>${esc(a.brand)}${a.model?' · '+esc(a.model):''}</small><h2>${esc(a.name)}</h2></div>`;
  const bosch = a.brand === 'Bosch';
  if (!bosch && a.brand !== 'Electrolux') {
    return `<article class="panel appliance-card"><div class="section-heading">${title}<span class="pill warning">Da identificare</span></div>
      <p>Modello e connessione da verificare in Liebherr SmartDevice.</p></article>`;
  }
  if (bosch && (!a.configured || a.cloud_status === 'authorization')) {
    return `<article class="panel appliance-card"><div class="section-heading">${title}<span class="pill warning">Da collegare</span></div>
      <p>Collega Home Connect per vedere programma e tempo residuo.</p>
      ${a.module_version?details([['Versione annunciata in rete',a.module_version]]):''}
      <div class="form-actions"><button class="btn primary" data-action="bosch-link">${a.configured?'Ricollega':'Collega'} Home Connect</button></div>
    </article>`;
  }
  const link = a.fresh?'Online':a.error?'Lettura non riuscita':a.connection==='disconnected'?'Offline':'Da verificare';
  const state = applianceStates[a.state] || a.state || 'Stato non disponibile';
  const fields = [];
  if (a.door) fields.push(['Porta', ({OPEN:'Aperta',CLOSED:'Chiusa',LOCKED:'Bloccata'})[a.door] || a.door]);
  if (a.fresh && a.program) fields.push(['Programma',a.program.replace(/_PR_.*$/,'').replaceAll('_',' ')]);
  if (a.fresh && a.phase) fields.push(['Fase',a.phase.replaceAll('_',' ')]);
  if (a.fresh && Number.isFinite(a.remaining_s)) fields.push(['Tempo residuo',Math.ceil(a.remaining_s/60)+' min']);
  if (Number.isFinite(a.cycles)) fields.push(['Cicli registrati',String(a.cycles)]);
  if (Array.isArray(a.alerts)) fields.push(['Avvisi',a.alerts.length?a.alerts.join(', '):'Nessuno']);
  return `<article class="panel appliance-card"><div class="section-heading">${title}<span class="pill ${a.fresh?'online':'warning'}">${link}</span></div>
    <p class="appliance-state">${bosch&&a.connection==='disconnected'?'Lavastoviglie non raggiungibile':`${a.fresh||!a.state?'':'Ultimo stato · '}${esc(state)}`}</p>${details(fields)}
    <p class="dialog-note">${a.observed_at?`${a.fresh?'Lettura cloud':'Dati salvati · letti dal cloud'} il ${operationDate(a.observed_at)}`:'In attesa della prima lettura'}</p></article>`;
}

function appliancesView() {
  const a = S.appliances || {devices:[]};
  const notes = {authorization:'Accesso Electrolux da ricollegare.',offline:'Cloud Electrolux non raggiungibile. Le letture salvate restano visibili.',
    partial:'Una delle letture Electrolux non è disponibile.',checking:'Lettura dei dispositivi in corso.'};
  const bosch = a.devices.find(d=>d.brand==='Bosch');
  const refresh = a.configured||bosch?.configured?`<button class="btn primary" data-action="appliances-refresh" ${a.status==='checking'||bosch?.busy?'disabled':''}>${icon('refresh')}Aggiorna stati</button>`:'';
  return header('Elettrodomestici','Stato e letture di lavanderia e cucina.',refresh+btn('Firmware','appliances-firmware','devices'))+
    (notes[a.status]?`<p class="alert" role="status">${notes[a.status]}</p>`:'')+
    `<div class="appliance-grid">${a.devices.map(applianceCard).join('')}</div>`;
}

function showBoschLink() {
  const configured=S.appliances?.devices.find(d=>d.brand==='Bosch')?.configured;
  modal('Collega Home Connect','Accesso in sola lettura alla lavastoviglie Bosch.',`
    <form data-form="bosch-link">
      <label class="field">Client ID del portale Home Connect
        <input name="client_id" type="text" minlength="64" maxlength="64" spellcheck="false"
          autocomplete="off" autocapitalize="off" ${configured?'placeholder="Lascia vuoto per riusare quello salvato"':'required'}>
      </label>
      <div class="form-actions"><button class="btn primary" type="submit">Ottieni il codice</button></div>
    </form>`);
}
async function beginBoschLink(identifier) {
  const result = await api('appliances/bosch/link/begin',identifier?{client_id:identifier}:{});
  modal('Autorizza Home Connect','Apri il link e inserisci il codice con il tuo account Home Connect.',`
    <p class="device-link-code">${esc(result.code)}</p>
    <p><a href="${esc(result.url)}" target="_blank" rel="noopener noreferrer">Apri Home Connect</a></p>
    <p id="bosch-link-status" class="page-description" role="status">Dopo avere autorizzato l’accesso, premi «Verifica collegamento».</p>
    <div class="form-actions"><button class="btn primary" data-action="bosch-link-verify">Verifica collegamento</button></div>`);
}
async function verifyBoschLink(button) {
  button.disabled=true;
  const status=$('#bosch-link-status');
  try {
    const result=await api('appliances/bosch/link/verify',{});
    if(result.linked){
      $('#dialog').close();
      toast('Lavastoviglie collegata a Home Connect.');
      await poll();
    }else{
      status.textContent=result.message;
    }
  }catch(err){
    status.textContent=err.message;
  }finally{
    button.disabled=false;
  }
}
let firmwareBrand='all';
function firmwareView() {
  const f=S.firmware||{devices:[],busy:false};
  const rows=f.devices.filter(d=>firmwareBrand==='all'||d.brand===firmwareBrand);
  const labels={available:'Disponibile',current:'Nessuna nuova versione',vendor:'Gestito dal produttore',
    external:'Verifica cloud separata',unreachable:'Da verificare',updating:'Aggiornamento in corso',
    unconfirmed:'Esito da verificare',vendor_updating:'Già in aggiornamento',cached:'Dati salvati'};
  const brands=['BTicino','Sonoff','Tado','Shelly',...(f.devices.some(d=>d.brand==='Electrolux')?['Electrolux']:[])];
  return `<h2>Firmware dei dispositivi</h2><p>Versioni installate e disponibilità di aggiornamenti.</p>
    <div class="panel"><div class="section-heading"><h3>${f.devices.length} componenti fisici</h3>
      <button class="btn primary" data-action="firmware-audit" ${f.busy?'disabled':''}>${icon('refresh')}${f.phase==='checking'?'Audit in corso…':'Esegui audit'}</button></div>
      <p class="dialog-note" role="status">${f.phase==='checking'?`${f.progress} di ${f.total} componenti verificati`:f.phase==='updating'?'Aggiornamento in corso. Mantieni alimentazione e rete disponibili.':f.phase==='unconfirmed'?'Ultima operazione da verificare.':'L’installazione richiede una conferma separata.'}</p>
      <label class="field firmware-filter">Produttore<select data-firmware-brand>${[['all','Tutti'],...brands.map(b=>[b,b])].map(([v,n])=>`<option value="${v}" ${firmwareBrand===v?'selected':''}>${n}</option>`).join('')}</select></label>
    </div><div class="firmware-list">${rows.map(d=>{
      const versions = d.brand==='Electrolux'
        ? details([['Modulo Wi-Fi',d.network_firmware],['Scheda principale',d.main_board_firmware],['Interfaccia',d.ui_firmware]])
        : `<div class="details-grid"><div class="detail-item"><small>Versione installata rilevata</small><strong>${esc(d.version||'Non disponibile')}</strong><small>${d.version_at?operationDate(d.version_at):'Esegui un audit per leggerla'}</small></div>
            <div class="detail-item"><small>${d.brand==='Sonoff'?'Ultima proposta cloud salvata':'Versione proposta dal dispositivo'}</small><strong>${esc(d.offered_version||'Verifica gestita dal produttore')}</strong><small>${d.offer_at?operationDate(d.offer_at):esc(d.manager)}</small></div></div>`;
      return `<article class="panel firmware-row"><div class="section-heading"><div><small>${esc(d.brand)} · ${esc(d.model)}</small><h3>${esc(d.name)}</h3></div>
        <span class="pill ${['available','unreachable','unconfirmed','updating','vendor_updating','cached'].includes(d.status)?'warning':d.status==='current'?'online':''}">${labels[d.status]||'Da verificare'}</span></div>
        ${versions}<p class="dialog-note">${esc(d.message||d.manager)}${d.source?' · '+esc(d.source):''}
        ${d.brand==='Electrolux'&&d.version_at?' · '+operationDate(d.version_at):''}</p>
        ${d.can_update?`<button class="btn" data-firmware-preview="${esc(d.key)}">Aggiorna · anteprima</button>`:''}</article>`;
    }).join('')}</div><div class="alert">I dati eWeLink conservano la data dell’ultima verifica cloud. Gli aggiornamenti disponibili da qui riguardano gli Shelly EM verificati.</div>`;
}
document.addEventListener('change',e=>{if(e.target.matches('[data-firmware-brand]')){firmwareBrand=e.target.value;render(true);}});
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b||b.disabled)return;
if(b.dataset.action==='appliances'){navigate('appliances');return;}
if(b.dataset.action==='bosch-link')return showBoschLink();
if(b.dataset.action==='bosch-link-verify')return verifyBoschLink(b);
if(b.dataset.action==='appliances-firmware'){settingsTab='firmware';firmwareBrand=S.firmware?.devices.some(d=>d.brand==='Electrolux')?'Electrolux':'all';navigate('settings');return;}
if(b.dataset.action==='appliances-refresh'){
  b.disabled=true;
  try {
    S.appliances=await api('appliances/refresh',{});
    render(true);
  } catch(err) {toast(err.message);b.disabled=false;}
  return;
}
if(b.dataset.action==='firmware-audit'){b.disabled=true;try{await api('firmware/audit',{});toast('Audit avviato: puoi seguirlo in questa schermata.');await poll();}catch(err){toast(err.message);b.disabled=false;}return;}
if(b.dataset.firmwarePreview){b.disabled=true;try{const p=await api('firmware/preview',{key:b.dataset.firmwarePreview});modal('Aggiorna '+p.name,'Un solo dispositivo. Il comando non viene ripetuto automaticamente.',`<div class="details-grid"><div class="detail-item"><small>Versione attuale</small><strong>${esc(p.before)}</strong></div><div class="detail-item"><small>Versione proposta</small><strong>${esc(p.expected)}</strong></div></div><p>${esc(p.note)}</p><div class="form-actions"><button class="btn" data-action="close-dialog">Annulla</button><button class="btn primary" data-firmware-confirm="${esc(p.token)}">Conferma aggiornamento</button></div>`);}catch(err){toast(err.message);}finally{b.disabled=false;}return;}
if(b.dataset.firmwareConfirm){b.disabled=true;try{await api('firmware/start',{token:b.dataset.firmwareConfirm});$('#dialog').close();await poll();toast('Aggiornamento richiesto. Attendi la verifica della nuova versione.');}catch(err){toast(err.message);b.disabled=false;}}
});

const monthNames=['Gennaio','Febbraio','Marzo','Aprile','Maggio','Giugno','Luglio','Agosto','Settembre','Ottobre','Novembre','Dicembre'];
let energyMode='live',energyReport=null,energyError='',energyLoading=false,energyRequest=0;
let energyFilters={year:new Date().getFullYear(),compare:new Date().getFullYear()-1,month:'all',zone:'all'};
function historyQuery(){return new URLSearchParams(energyFilters).toString();}
async function loadEnergyHistory(){const request=++energyRequest,query=historyQuery();energyLoading=true;energyError='';try{const r=await fetch('/api/energy/history?'+query);const data=await r.json();if(request!==energyRequest)return;if(!r.ok)throw Error(data.error||'Storico non disponibile');energyReport=data;}catch(e){if(request===energyRequest)energyError=e.message;}finally{if(request===energyRequest){energyLoading=false;if(route==='energy')render(true);}}}
function energyTabs(){return `<div class="energy-tabs" role="group" aria-label="Vista energia"><button class="filter ${energyMode==='live'?'active':''}" data-energy-tab="live" aria-pressed="${energyMode==='live'}">Adesso</button><button class="filter ${energyMode==='history'?'active':''}" data-energy-tab="history" aria-pressed="${energyMode==='history'}">Storico</button></div>`;}
function energyView(){return energyMode==='live'?energyLiveView()+energySecondary():energyHistoryView();}
function energyHistoryView(){
const r=energyReport,f=energyFilters,selected=r?.months.filter(x=>f.month==='all'||x.month===Number(f.month))||[],previous=r?.comparison.filter(x=>f.month==='all'||x.month===Number(f.month))||[];
const sum=rows=>rows.some(x=>x.kwh!==null)?rows.reduce((n,x)=>n+(x.kwh??0),0):null,total=sum(selected),prior=sum(previous);
const controls=`<div class="panel history-filters"><label>Anno<input type="number" min="2000" max="2100" value="${f.year}" data-energy-filter="year"></label><label>Mese<select data-energy-filter="month"><option value="all">Tutti i 12 mesi</option>${monthNames.map((n,i)=>`<option value="${i+1}" ${String(f.month)===String(i+1)?'selected':''}>${n}</option>`).join('')}</select></label><label>Zona<select data-energy-filter="zone">${[['all','Tutta la casa'],['1','Zona 1'],['2','Zona 2']].map(([v,n])=>`<option value="${v}" ${f.zone===v?'selected':''}>${n}</option>`).join('')}</select></label><label>Confronta con<input type="number" min="2000" max="2100" value="${f.compare}" data-energy-filter="compare"></label><a class="btn" href="/api/energy/export.csv?${historyQuery()}" download>Esporta CSV</a><button class="btn" data-action="history-refresh" ${energyLoading?'disabled':''}>Aggiorna</button></div>`;
if(energyLoading&&!r)return controls+'<div class="empty-state">Caricamento dello storico…</div>';
if(energyError)return controls+`<div class="empty-state">${esc(energyError)}</div>`;
if(!r)return controls;
const max=Math.max(1,...r.months.map(x=>x.kwh||0),...r.comparison.map(x=>x.kwh||0));
const bars=`<div class="history-bars" role="group" aria-label="Confronto mensile in kWh">${r.months.map((m,i)=>`<button class="history-month ${String(f.month)===String(i+1)?'selected':''}" data-history-month="${i+1}" aria-label="${monthNames[i]}: ${m.kwh===null?'dati mancanti':fmt(m.kwh,2)+' kWh'}, ${m.quality==='complete'?'completo':'parziale'}"><span class="bar-pair"><i class="bar-current ${m.kwh===null?'missing':''}" style="--bar-height:${96*(m.kwh??0)/max}%"></i><i class="bar-previous ${r.comparison[i].kwh===null?'missing':''}" style="--bar-height:${96*(r.comparison[i].kwh??0)/max}%"></i></span><span>${monthNames[i].slice(0,3)}</span></button>`).join('')}</div>`;
return `${controls}<div class="history-summary"><section class="panel"><small>${f.month==='all'?'Anno '+f.year:monthNames[Number(f.month)-1]+' '+f.year} · ${f.zone==='all'?'Tutta la casa':'Zona '+f.zone}</small><div class="number">${num(total,'kWh',2)}</div><p>${r.complete?'Periodo completo':'Periodo parziale: considera la copertura dei dati'}</p></section><section class="panel"><small>Stesso periodo · ${r.compare_year}</small><div class="number">${num(prior,'kWh',2)}</div><p>${total!==null&&prior!==null?`Differenza registrata: ${fmt(total-prior,2)} kWh${selected.every(x=>x.quality==='complete')&&previous.every(x=>x.quality==='complete')?'':' · confronto parziale'}`:'Confronto disponibile quando saranno raccolti entrambi i periodi.'}</p></section></div><div class="history-overview"><section class="panel"><div class="section-heading"><h2>I dodici mesi</h2><small><span class="legend-current">● ${r.year}</span> · ● ${r.compare_year}</small></div>${bars}<button class="btn history-help" data-action="energy-history-help">Copertura e dati mancanti</button></section><section class="panel"><div class="table-wrap"><table class="inventory-table history-table"><thead><tr><th>Mese</th><th>${r.year} kWh</th><th>${r.compare_year} kWh</th><th>Copertura</th><th>Qualità</th></tr></thead><tbody>${selected.map(m=>`<tr><td>${monthNames[m.month-1]}</td><td>${fmt(m.kwh,2)}</td><td>${fmt(r.comparison[m.month-1].kwh,2)}</td><td>${fmt(m.coverage_percent,2)}%</td><td>${m.quality==='complete'?'Completo':m.quality==='partial'?'Parziale':'Nessun dato'}${m.gaps?` · ${m.gaps} intervalli incerti`:''}</td></tr>`).join('')}</tbody></table></div></section></div>`;
}
function currentSceneJob(){
  return S.scenes?.active||S.scenes?.jobs?.[0];
}
function sceneJobStatus(job){
  return ({running:'In corso',done:'Confermato',partial:'Parziale'})[job.status]||'Da verificare';
}
function sceneJobDetails(job){
  if(!job)return '';
  return `<p class="compact-note">${esc(job.message)}</p><div class="scene-preview">${job.results.map(x=>
    `<div class="event-row"><span>${esc(roomName(S.devices.find(d=>d.id===x.id)?.room))} · ${esc(x.name)}</span><small>${esc(x.message||'In corso…')}</small></div>`).join('')}</div>`;
}
function scenesView(){
  const state=S.scenes||{},job=currentSceneJob(),disabled=state.active||state.stopping?'disabled':'';
  const definitions=new Map((state.definitions||[]).map(s=>[s.id,s]));
  const featured=['leave','return'].map(id=>{
    const s=definitions.get(id);
    return s?`<button class="panel scene-feature" data-scene="${id}" ${disabled}>
      <span class="scene-icon">${icon(s.icon)}</span>
      <span><strong>${esc(s.name)}</strong><small>Scegli le funzioni</small></span>
      ${icon('chevron')}
    </button>`:'';
  }).join('');
  const groups=[
    ['Luci','bulb',['lights-on','lights-off']],
    ['Riscaldamento','temp',['frost','climate-restore']],
    ['Tapparelle','blinds',['shutters-up','shutters-down']],
    ['Boiler','plug',['boilers-on','boilers-off']],
  ];
  return `<div class="scene-feature-grid">${featured}</div><div class="scenes-grid">${groups.map(([title,mark,ids])=>
    `<section class="panel scene-card" aria-label="${title}">
      <div class="compact-card-heading"><div>${icon(mark)}<h2>${title}</h2></div></div>
      ${ids.filter(id=>definitions.has(id)).map(id=>`<button class="btn" data-scene="${id}" ${disabled}>${esc(definitions.get(id).name)}</button>`).join('')}
      ${mark==='blinds'?'<button class="btn danger" data-action="scene-stop">Ferma tutte le tapparelle</button>':''}
      ${mark==='plug'&&!state.boilers_configured?'<p class="compact-note">Da configurare</p>':''}
    </section>`).join('')}</div>
    ${job?`<button class="panel compact-result scene-results" data-action="scene-results">
      <span><strong>${job.status==='running'?'Scenario in corso':'Ultimo scenario'}</strong><small>${esc(definitions.get(job.scene)?.name||job.message)} · ${operationDate(job.at)}</small></span>
      <span class="pill ${job.status==='done'?'online':'warning'}">${sceneJobStatus(job)}</span>${icon('chevron')}
    </button>`:''}`;
}


function chooseScene(id,deviceId){if(id==='leave'||id==='return'){modal(id==='leave'?'Esco di casa':'Rientro a casa','Scegli le funzioni da includere. Potrai verificare i dispositivi prima di confermare.',`<div class="scene-choices">${[['lights',id==='leave'?'Spegni tutte le luci':'Ripristina le luci precedenti'],['climate',id==='leave'?'Antigelo manuale 5 °C':'Ripristina il riscaldamento'],['shutters',id==='leave'?'Avvia la discesa delle tapparelle':'Avvia la salita delle tapparelle']].map(([key,title])=>`<label><input type="checkbox" value="${key}" ${key==='shutters'?'':'checked'}><span>${title}</span></label>`).join('')}${S.scenes.boilers_configured?`<label><input type="checkbox" value="boilers"><span>${id==='leave'?'Spegni i boiler':'Accendi i boiler'}</span></label>`:''}</div><div class="form-actions"><button class="btn primary" data-scene-preview="${id}">Vedi anteprima</button></div>`);}else previewScene(id,undefined,deviceId);}
async function previewScene(id,groups,deviceId){try{const p=await api('scenes/preview',{scene:id,...(groups?{groups}:{}),...(deviceId?{device_id:deviceId}:{})});const title=deviceId&&p.plan[0]?`${id==='boilers-on'?'Accendi':'Spegni'} ${p.plan[0].name}`:S.scenes.definitions.find(s=>s.id===id)?.name||'Scenario';modal(title,'Nessun comando è stato ancora inviato. Controlla l’elenco, poi conferma.',`<div class="scene-preview">${p.plan.map(x=>`<div class="scene-preview-row"><div><strong>${esc(roomName(x.room))} · ${esc(x.name)}</strong><small>${x.skip?esc(x.skip):x.group==='lights'||x.group==='boilers'?((x.desired.relay_on??x.desired.on)?'Accendi':'Spegni'):x.group==='climate'?`${fmt(x.desired.setpoint_c)} °C · ${x.desired.mode==='off'?'spento':'riscaldamento'}`:x.commands[0].value==='up'?'Avvia salita':'Avvia discesa'}</small></div><span class="pill ${x.skip?'warning':'online'}">${x.skip?'Saltato':'Incluso'}</span></div>`).join('')||'<p>Nessun dispositivo disponibile per questa funzione.</p>'}</div>${p.plan.some(x=>x.group==='shutters')?'<p class="compact-note">Le tapparelle confermano il comando di movimento. La posizione finale non è misurata.</p>':''}${id==='frost'||id==='leave'&&groups?.includes('climate')?'<p class="compact-note">Antigelo a 5 °C. La durata resta gestita da Tado.</p>':''}<div class="form-actions"><button class="btn" data-action="close-dialog">Annulla</button><button class="btn primary" data-scene-confirm="${esc(p.token)}" ${p.plan.some(x=>!x.skip)?'':'disabled'}>Conferma scenario</button></div>`);}catch(e){toast(e.message);}}
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b||b.disabled)return;if(b.dataset.energyTab){energyMode=b.dataset.energyTab;if(energyMode==='history')await loadEnergyHistory();render(true);return;}if(b.dataset.historyMonth){energyFilters.month=b.dataset.historyMonth;await loadEnergyHistory();return;}if(b.dataset.scene)return chooseScene(b.dataset.scene,b.dataset.sceneDevice);if(b.dataset.scenePreview)return previewScene(b.dataset.scenePreview,[...$('#dialog').querySelectorAll('input:checked')].map(i=>i.value));if(b.dataset.sceneConfirm){b.disabled=true;try{await api('scenes/start',{token:b.dataset.sceneConfirm});$('#dialog').close();navigate('scenes');await poll();}catch(err){toast(err.message);b.disabled=false;}return;}if(b.dataset.action==='scene-stop'){b.disabled=true;try{const r=await api('scenes/stop',{});toast(r.ok?'Stop confermato su tutte le tapparelle.':'Stop richiesto: verifica le tapparelle non confermate.');await poll();}catch(err){toast(err.message);}finally{b.disabled=false;}return;}if(b.dataset.action==='history-refresh')await loadEnergyHistory();});
document.addEventListener('change',async e=>{const key=e.target.dataset.energyFilter;if(!key)return;energyFilters[key]=e.target.value;energyReport=null;await loadEnergyHistory();});
const paths={home:'M3 10 12 3l9 7M5 9v11h5v-6h4v6h5V9',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 bulb:'M9 18h6m-5 3h4M8.5 14.5a6 6 0 1 1 7 0c-1 .8-1 1.5-1 2.5h-5c0-1 0-1.7-1-2.5',
 flame:'M12 22c-4.1 0-7-2.8-7-6.5 0-3 1.8-4.8 3.8-6.7.2 1.8 1.2 2.8 1.2 2.8 2.7-2.8 3.7-5.8 3.2-9.6 3.4 3.1 5.8 7.6 5.8 13.5 0 3.7-2.9 6.5-7 6.5z',
 temp:'M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 8v10m0 0h.01',
 energy:'m13 2-9 12h7l-1 8 10-13h-7z',settings:'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M10 3h4l1 3 3 1 3-1 2 4-2 2v3l2 2-2 4-3-1-3 1-1 3h-4l-1-3-3-1-3 1-2-4 2-2v-3L1 10l2-4 3 1 3-1z',
 sofa:'M5 11V7a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v4M5 17H3v-6h3v3h12v-3h3v6h-2M5 17v3m14-3v3M5 17h14',
 bed:'M3 18v3m18-3v3M3 11V5h18v13H3zm0 3h18M7 8h3m4 0h3',
 bath:'M3 12h18v3a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6zm2 0V5a3 3 0 0 1 6 0M6 21l-1 1m13-1 1 1',
 kitchen:'M5 3v7m3-7v7m-6-7v7h6M5 10v11M17 3v18m0-18c5 0 5 10 0 10',
 door:'M4 21h16M6 21V3h12v18M14 12h.01',chevron:'m9 5 7 7-7 7',back:'m14 5-7 7 7 7',
 arrow:'M5 12h14m-6-6 6 6-6 6',moon:'M21 12.7A9 9 0 0 1 11.3 3a9 9 0 1 0 9.7 9.7',
 expand:'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5',close:'m6 6 12 12M6 18 18 6',
 plug:'M7 3v5m10-5v5M5 8h14v4a7 7 0 0 1-14 0zm7 11v3',blind:'M4 3h16v18H4zm0 5h16M4 13h16M4 18h16',
 clock:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 6v6l4 2',
 battery:'M3 6h15a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1M22 10v4M6 10v4',
 batteryOk:'M3 6h15a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1M22 10v4M7 12l2.5 2.5 5-5',
 wifi:'M3 8a15 15 0 0 1 18 0M6 12a10 10 0 0 1 12 0m-9 4a5 5 0 0 1 6 0m-3 4h.01',
 info:'M12 11v6m0-10h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
 warning:'M10.3 4.3 3 17.7A1.5 1.5 0 0 0 4.3 20h15.4a1.5 1.5 0 0 0 1.3-2.3L13.7 4.3a2 2 0 0 0-3.4 0ZM12 9v4m0 3h.01',
 check:'m5 12 4 4L19 6',sound:'M11 4 5 9H2v6h3l6 5zm4 4a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
 refresh:'M20 7v5h-5M4 17v-5h5M5 7a8 8 0 0 1 13-2l2 2M4 17l2 2a8 8 0 0 0 13-2',devices:'M3 4h18v13H3zm5 17h8m-4-4v4',drop:'M12 2S5 10 5 15a7 7 0 0 0 14 0c0-5-7-13-7-13',power:'M12 2v10M6 5a9 9 0 1 0 12 0'};
function icon(name,cls=''){return `<svg class="icon ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]||paths.grid}"/></svg>`;}
const $=s=>document.querySelector(s),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(n,d=1)=>Number.isFinite(n)?n.toLocaleString('it-IT',{maximumFractionDigits:d,minimumFractionDigits:d}):'—';
const watt=n=>!Number.isFinite(n)?'—':Math.abs(n)>=1000?`${fmt(n/1000,2)} kW`:`${fmt(n,0)} W`;
const num=(n,unit,d=1)=>`${fmt(n,d)}<span class="unit">${unit}</span>`;
let roomTab='lights';let updateMessage='';
let networkPromptShown=false;const startedAt=Date.now();
let S=null,route='home',roomId=null,settingsTab='general',deviceFilter='Tutti',busy=new Set(),lastInteraction=Date.now(),sleeping=false,audioContext=null,lastAlarmSound=0,toastTimer,fetching=false;
const nav=[['home','home','Casa'],['rooms','grid','Stanze'],['climate','temp','Clima'],['energy','energy','Energia'],['devices','devices','Dispositivi'],['settings','settings','Impostazioni']];
function toast(message){const el=$('#toast');el.textContent=message;el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,6500);}
async function api(path,body,signal){const r=await fetch('/api/'+path,{signal,method:'POST',headers:{'Content-Type':'application/json','X-Casa-Token':S.token},body:JSON.stringify(body)});const data=await r.json();if(!r.ok)throw Error(data.error||'Operazione non riuscita');return data;}
function age(d){if(d.available)return 'Aggiornato in LAN';if(d.age_s!=null)return `Ultima lettura ${d.age_s<120?d.age_s+' s':Math.round(d.age_s/60)+' min'} fa`;return d.error||'In attesa della prima lettura';}
function badge(d){return `<span class="pill ${d.available?'online':'warning'}"><span class="dot"></span>${d.available?'Locale':d.status==='waiting'?'In attesa':'Non aggiornato'}</span>`;}
function roomName(id){return S.rooms.find(r=>r.id===id)?.name||S.room_options.find(r=>r.id===id)?.name||'Impianto';}
function ds(room){return S.devices.filter(d=>d.room===room);}
function header(title,desc='',actions='',eyebrow='CASA CONTROL'){return `<div class="page-heading"><div><p class="eyebrow">${eyebrow}</p><h1>${esc(title)}</h1>${desc?`<p class="page-description">${esc(desc)}</p>`:''}</div>${actions?`<div class="heading-actions">${actions}</div>`:''}</div>`;}
function btn(text,action,ic,cls=''){return `<button type="button" class="btn ${cls}" data-action="${action}">${ic?icon(ic):''}${text}</button>`;}
function alarm(){return S.energy.status==='alarm'?`<div class="alarm-banner" role="alert">${icon('energy')}<div><strong>Soglia di potenza superata</strong><p>${S.energy.complete?`${watt(S.energy.total_w)} assorbiti · limite ${watt(S.energy.limit_w)}`:'Letture incomplete: l’allarme precedente resta attivo.'}</p></div><button class="btn" data-route="energy">Dettaglio</button></div>`:'';}
// Local display preferences. These values never set thermostat targets.
const defaultComfort={min_c:19,max_c:23.5,min_rh:40,max_rh:60};
function roomComfort(r,limits=r.comfort||defaultComfort){
  const t=r.temperature_c,h=r.humidity_percent;
  if(!Number.isFinite(t)||!Number.isFinite(h)||h<0||h>100)return null;
  // Match the precision shown on the card, including values right on the limits.
  const temp=Math.round(t*10)/10,rh=Math.round(h);
  const heat=temp>limits.max_c?['warm','Caldo']:temp<limits.min_c?['cool','Freddo']:null;
  const moisture=rh>limits.max_rh?['wet','Umido']:rh<limits.min_rh?['dry','Secco']:null;
  const [key,label]=heat||moisture||['good','Comfort'];
  return {key,label,description:heat&&moisture?label+' e '+moisture[1].toLowerCase():label,temp,rh};
}

function roomCard(r){
  const c=roomComfort(r);
  const lights=r.lights_unknown?`${r.lights_on} ${r.lights_on===1?'accesa':'accese'} · ${r.lights_unknown} da verificare`:
    r.lights_on?`${r.lights_on} ${r.lights_on===1?'accesa':'accese'}`:'Luci spente';
  const info=r.lights_total?`<span class="light-state ${r.lights_on?'lit':''}">${icon('bulb')}${esc(lights)}</span>`:
    r.device_count?`<span>${r.device_count} ${r.device_count===1?'dispositivo':'dispositivi'}</span>`:'<span class="empty-room">Da configurare</span>';
  return `<button class="room-card ${c?'comfort-'+c.key:''}" data-room="${r.id}" aria-label="Apri ${esc(r.name)}" ${c?`aria-description="${c.description}, ${fmt(c.temp)} gradi, umidità ${c.rh}%"`:''}>
    <div class="room-top"><span class="room-symbol">${icon(r.icon)}</span>${c?`<span class="feel">${c.label}</span>`:''}<span class="zone">${r.zone?'Zona '+r.zone:r.device_count?'Zona da associare':'Nessun dispositivo'}</span></div>
    <h3>${esc(r.name)}</h3>
    <div class="room-stats">
      ${Number.isFinite(r.temperature_c)?`<span class="temperature">${fmt(c?.temp??r.temperature_c)}°</span>`:''}
      ${c?`<span class="moist"><svg aria-hidden="true" viewBox="0 0 16 20" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M8 1.8C6 5 2 9.2 2 12.5a6 6 0 0012 0C14 9.2 10 5 8 1.8z"/></svg>${c.rh}%</span>`:''}
      ${info}
    </div>${icon('chevron','chevron')}
  </button>`;
}

function comfortButton(r){
  const c=roomComfort(r);
  return `<button type="button" class="btn comfort-open ${c?'comfort-'+c.key:''}" data-action="comfort">${icon('temp')}Benessere${c?' · '+c.label:''}</button>`;
}

function comfortChart(r,limits){
  const c=roomComfort(r,limits);
  if(!c)return '<p class="dialog-note">Indicatore in attesa di temperatura e umidità aggiornate.</p>';
  // The central square represents the chosen intervals. Keep outliers on the dial.
  const axis=(v,min,max)=>Math.max(-55,Math.min(55,30*(2*v-min-max)/(max-min)));
  const x=axis(c.rh,limits.min_rh,limits.max_rh),y=-axis(c.temp,limits.min_c,limits.max_c);
  return `<div class="comfort-gauge comfort-${c.key}">
    <svg viewBox="-150 -112 300 224" aria-hidden="true">
      <circle r="82" fill="none" stroke="#617486"/>
      <path d="M-82 0H82M0 -82V82" stroke="#526370" stroke-dasharray="3 4"/>
      <rect x="-30" y="-30" width="60" height="60" rx="3" stroke="#63cda2" fill="#63cda229"/>
      <text y="-94">Caldo</text><text y="106">Freddo</text><text x="-115" y="5">Secco</text><text x="115" y="5">Umido</text>
      <circle cx="${x}" cy="${y}" r="6" fill="currentColor" stroke="#10161b" stroke-width="2"/>
    </svg>
    <div><strong>${c.description}</strong><b>${fmt(c.temp)} °C</b><b>${c.rh}%</b><small>Il riquadro verde indica la tua zona di comfort.</small></div>
  </div>`;
}

function comfortFields(limits){
  return [['min_c','Temperatura minima'],['max_c','Temperatura massima'],['min_rh','Umidità minima'],['max_rh','Umidità massima']].map(([key,title])=>{
    const temp=key.endsWith('_c');
    return `<div><small>${title}</small><div class="comfort-step">
      <button type="button" data-action="comfort-step" data-delta="-1" aria-label="Riduci ${title.toLowerCase()}">−</button>
      <input type="hidden" name="${key}" value="${esc(limits[key])}"><output>${fmt(limits[key],temp?1:0)}${temp?'°':'%'}</output>
      <button type="button" data-action="comfort-step" data-delta="1" aria-label="Aumenta ${title.toLowerCase()}">+</button>
    </div></div>`;
  }).join('');
}
function comfortValues(form){
  return Object.fromEntries([...new FormData(form)].map(([key,v])=>[key,Number(v)]));
}
function comfortAction(action,b){
  const r=S.rooms.find(room=>room.id===roomId);
  if(!r)return;
  if(action==='comfort'){
    const limits=r.comfort||defaultComfort;
    return modal('Benessere · '+r.name,'Le soglie cambiano solo gli indicatori del pannello. Il riscaldamento resta invariato.',
      `<form data-form="comfort" data-id="${r.id}">
        <div id="comfort-chart">${comfortChart(r,limits)}</div>
        <div class="comfort-fields">${comfortFields(limits)}</div>
        <div class="comfort-error" role="status"></div>
        <div class="form-actions"><button type="button" class="btn" data-action="comfort-reset">Valori iniziali</button><button type="submit" class="btn primary">Salva soglie</button></div>
      </form>`);
  }
  const f=b.form;
  if(action==='comfort-reset')f.querySelector('.comfort-fields').innerHTML=comfortFields(defaultComfort);
  else{
    const input=b.parentElement.querySelector('input'),key=input.name,temp=key.endsWith('_c');
    const next=Number(input.value)+Number(b.dataset.delta)*(temp?0.5:1);
    const min=key.startsWith('min'),other=Number(f.elements[(min?'max':'min')+key.slice(3)].value);
    if(next<(temp?5:0)||next>(temp?35:100)||(min?next>=other:next<=other)){
      f.querySelector('.comfort-error').textContent='Limite raggiunto. Il minimo deve restare inferiore al massimo.';
      return;
    }
    input.value=next;
    b.parentElement.querySelector('output').textContent=fmt(next,temp?1:0)+(temp?'°':'%');
  }
  f.querySelector('.comfort-error').textContent='';
  $('#comfort-chart').innerHTML=comfortChart(r,comfortValues(f));
}
function unusualEnergyZones(){
  return [...new Set((S.insights?.alerts||[]).filter(a=>!a.cleared_at).map(a=>a.zone))];
}
const overloadReviewMs=10*60*1000;
function visibleEnergyOverload(){
  const {status,last_overload:last}=S.energy;
  if(status==='alarm')return last;
  const clearedAt=last?.cleared_at;
  return Number.isFinite(clearedAt)&&Date.now()<clearedAt*1000+overloadReviewMs?last:null;
}
function isValve(d){return d.brand==='Tado'&&d.kind==='thermostat';}
function valveBattery(d){
  if(!isValve(d))return null;
  const {battery_level:level,battery_percent:p}=d.available?d.state:{};
  const percent=Number.isFinite(p)&&p>=0&&p<=100?p:null;
  const critical=level==='critical';
  const low=critical||level==='warning'||(percent!==null&&percent<10);
  if(!low&&level!=='ok'&&percent===null)return null;
  const label=critical?'Critica':low?'Bassa':'Normale';
  return {low,critical,label:percent===null?label:label+' · '+fmt(percent,percent%1?1:0)+'%'};
}
function lowBatteries(){
  return S.devices.filter(d=>valveBattery(d)?.low).sort((a,b)=>
    Number(valveBattery(b).critical)-Number(valveBattery(a).critical)||roomName(a.room).localeCompare(roomName(b.room),'it'));
}
function batteryButton(){
  const low=lowBatteries();
  if(!low.length)return '';
  const count=low.length===1?'1 valvola da ricaricare':low.length+' valvole da ricaricare';
  return `<button type="button" class="icon-button battery-alert ${valveBattery(low[0]).critical?'critical':''}" aria-label="${count}" aria-haspopup="dialog" data-action="battery-alert">${icon('battery')}<b>${low.length}</b></button>`;
}
function batteryDetails(){
  const low=lowBatteries();
  const unknown=S.devices.filter(d=>isValve(d)&&!valveBattery(d)).length;
  return (low.length?low.map(d=>{
    const b=valveBattery(d);
    const name=d.name&&d.name!=='Testa termostatica'?d.name:'Valvola';
    return `<div class="battery-row ${b.critical?'critical':''}">${icon('battery')}
      <div><strong>${esc(roomName(d.room))}</strong><small>${esc(name)} · …${esc(d.serial.slice(-4))}</small></div>
      <b>${b.label}</b></div>`;
  }).join(''):'<p>Nessun avviso di batteria sulle valvole raggiungibili.</p>')+
  (unknown?`<p class="dialog-note">Stato batteria non disponibile per ${unknown} ${unknown===1?'valvola':'valvole'}.</p>`:'');
}
function energyAlertButton(){
  const active=S.energy.status==='alarm';
  const unusual=unusualEnergyZones().length>0;
  const label=active?'Allarme potenza attivo':unusual?'Consumi insoliti da verificare':visibleEnergyOverload()?'Ultimo sovraccarico rientrato':'';
  return label?`<button id="energy-alert-button" class="icon-button energy-alert ${active?'is-active':unusual?'is-unusual':''}"
    type="button" data-action="energy-alert" aria-haspopup="dialog" aria-label="${label}: apri dettagli" title="${label}">${icon('warning')}</button>`:'';
}
function energyAlertDetails(){
  const energy=S.energy, last=visibleEnergyOverload(), active=energy.status==='alarm';
  const rows=[];
  if(active||last){
    rows.push(['Potenza attuale',energy.complete?watt(energy.total_w):'Letture incomplete']);
    rows.push([active?'Limite':'Limite al rilevamento',watt(active?energy.limit_w:last.limit_w)]);
  }
  if(last){
    rows.push(['Inizio rilevato',operationDate(last.started_at)]);
    rows.push(['Picco rilevato',watt(last.peak_w)]);
    if(last.cleared_at)rows.push(['Rientro rilevato',operationDate(last.cleared_at)]);
  }
  const heading=active?'Allarme potenza attivo':last?'Sovraccarico rientrato':'';
  const zones=unusualEnergyZones();
  return `${heading?`<h3>${heading}</h3>${active&&!energy.complete?'<p class="dialog-note">L’allarme resta attivo in attesa di nuove letture.</p>':''}${details(rows)}`:''}
    ${zones.length?`<p class="dialog-note">Consumi insoliti da verificare · ${esc(zones.map(zone=>'Zona '+zone).join(', '))}</p>`:''}
    ${heading||zones.length?'':'<p class="dialog-note">Nessun avviso attivo.</p>'}`;
}
function openEnergyAlert(){
  modal('Avvisi energia','',`<div id="energy-alert-details">${energyAlertDetails()}</div>
    <div class="form-actions"><button type="button" class="btn" data-action="energy-alert-open-page">Apri Energia</button></div>`);
}
let tadoBusy=false;
function heatingQuickActions(){
  const state=S.tado_actions;
  if(!state)return '';
  const until=state.boost_until ? romeTime(new Date(state.boost_until*1000)) : '';
  const disabled=tadoBusy||state.busy||ambientFailure||S.scenes?.active||S.scenes?.stopping?'disabled':'';
  const info=!state.configured?'Collega l’account Tado per attivare i comandi.'
    :until?`Fine prevista alle ${until}`
    :state.last_action==='resume'?'Programmazione ripristinata'
    :'Tutte le valvole al massimo per 30 min.';
  return `<section class="quick-action tado-quick" aria-label="Riscaldamento Tado">
    <div class="quick-action-heading"><span class="quick-action-icon">${icon('flame')}</span><div><h2>Riscaldamento Tado</h2><p>${esc(info)}</p></div></div>
    <div class="quick-action-buttons">${state.configured
      ?`<button class="btn heating-boost" data-heating="boost" ${disabled}>${icon('flame')}Riscaldamento rapido</button>
        <button class="btn" data-heating="resume" ${disabled}>${icon('refresh')}Ripristino del riscaldamento</button>`
      :`<button class="btn heating-boost" data-heating="link" ${disabled}>Collega Tado</button>`}</div>
  </section>`;
}
async function heatingAction(button){
  if(tadoBusy)return;
  const action=button.dataset.heating;
  tadoBusy=true;
  button.disabled=true;
  render();
  try{
    const result=await api(`tado/actions/${action}`,{});
    if(action==='link'){
      modal('Collega Tado','Apri la pagina di accesso Tado anche dal telefono e inserisci il codice.',`
        <p class="device-link-code">${esc(result.code)}</p>
        <p><a href="${esc(result.url)}" target="_blank" rel="noopener noreferrer">login.tado.com/oauth2/device</a></p>
        <p id="tado-link-status" role="status" class="page-description">Dopo avere autorizzato Casa Control, premi «Verifica collegamento».</p>
        <div class="form-actions"><button class="btn primary" data-heating="verify">Verifica collegamento</button></div>`);
    }else if(action==='verify'){
      if(result.linked){$('#dialog').close();toast('Account Tado collegato.');}
      else if($('#tado-link-status'))$('#tado-link-status').textContent=result.message;
    }else{
      S.tado_actions=result;
      toast(action==='boost'?'Tado ha accettato il riscaldamento rapido per 30 minuti.':'Tado ha accettato il ripristino della programmazione.');
    }
    await poll();
  }catch(err){
    if(action==='verify'&&$('#dialog').open&&$('#tado-link-status'))$('#tado-link-status').textContent=err.message;
    else toast(err.message);
    await poll();
  }finally{
    tadoBusy=false;
    button.disabled=false;
    render();
  }
}
function boilerQuickActions(){
  if(!S.scenes?.boilers_configured)return '';
  const boilers=S.devices.filter(d=>d.boiler_control).sort((a,b)=>a.name.localeCompare(b.name,'it'));
  const sceneBusy=ambientFailure||S.scenes.active||S.scenes.stopping;
  return `<section class="quick-action boiler-quick" aria-label="Azioni rapide dei boiler">
    <div class="quick-action-heading"><span class="quick-action-icon">${icon('plug')}</span><h2>Boiler</h2></div>
    <div class="boiler-quick-groups">${boilers.map(d=>{
      const disabled=sceneBusy||!d.controllable?'disabled':'';
      const name=esc(d.name);
      const target=esc(d.id);
      const relay=d.available?d.state?.relay_on:null;
      const status=relay===true?'on':relay===false?'off':'stale';
      const statusText={on:'Acceso',off:'Spento',stale:'Non aggiornato'}[status];
      const command=relay===true?'Spegni':'Accendi';
      return `<div class="boiler-quick-group" role="group" aria-label="${name}">
        <div class="boiler-quick-label">
          <strong>${esc(d.name.replace(/^Boiler\s+/i,''))}</strong>
          <small class="boiler-quick-status is-${status}">${statusText}</small>
        </div>
        ${relay===true?`<div class="boiler-quick-power"><small>Potenza ora</small><strong>${watt(d.state.power_w)}</strong></div>`:''}
        ${status!=='stale'?`<button class="btn ${relay===false?'primary':''}" data-scene="${relay?'boilers-off':'boilers-on'}" data-scene-device="${target}" aria-label="${command} ${name}" ${disabled}>${command}</button>`:''}
      </div>`;
    }).join('')}</div>
  </section>`;
}
function homeView(){const energy=S.energy;const lights=S.devices.filter(d=>['light','dimmer'].includes(d.kind));const on=lights.filter(d=>d.available&&d.state.on).length,unknown=lights.filter(d=>!d.available).length;const ambient=S.devices.find(d=>d.kind==='sensor'&&d.room==='soggiorno'&&d.available);const rooms=S.rooms.filter(r=>!['camera-da-letto','da-associare'].includes(r.id));const extra=S.rooms.filter(r=>['camera-da-letto','da-associare'].includes(r.id));return `${header('La tua casa','Luci, clima ed energia. Tutto a portata di mano.',btn('Prima di uscire','departure','door')+btn('Scenari','scenes','grid')+btn('Impostazioni','settings','settings'),new Date().toLocaleDateString('it-IT',{weekday:'long',day:'numeric',month:'long'}))}<div class="quick-actions">${heatingQuickActions()}${boilerQuickActions()}</div><div class="summary-grid"><button class="summary-card energy" data-route="energy"><span class="label">Potenza di casa ${icon('energy')}</span><span class="number">${energy.total_w==null?'—':num(energy.total_w/1000,'kW',2)}</span><span class="support"><span>${energy.margin_w==null?'In attesa dei quattro circuiti':`${watt(energy.margin_w)} di margine`}</span><span>Limite ${watt(energy.limit_w)}</span></span><div class="meter-track ${energy.status}"><div class="fill" style="width:${energy.total_w==null?0:Math.max(0,Math.min(100,energy.total_w/energy.limit_w*100))}%"></div></div></button><button class="summary-card" data-action="lights"><span class="label">Luci accese ${icon('bulb')}</span><span class="number">${on}<span class="unit">/ ${lights.length}</span></span><span class="support">${unknown?`${unknown} stati da verificare`:'Tutti gli stati aggiornati'}</span>${icon('chevron','arrow')}</button><button class="summary-card" data-room="soggiorno"><span class="label">Temperatura ambiente ${icon('temp')}</span><span class="number">${num(ambient?.state.temperature_c,'°C')}</span><span class="support">Soggiorno · ${ambient?`${fmt(ambient.state.humidity_percent,0)}% umidità`:'sensore non disponibile'}</span>${icon('chevron','arrow')}</button></div><div class="section-heading"><h2>Le tue stanze <span class="count">${rooms.length} ambienti</span></h2><button class="text-button" data-route="rooms">Tutte le stanze ${icon('arrow')}</button></div><div class="rooms-grid">${rooms.map(roomCard).join('')}</div>${extra.length?`<div class="association-note"><small>${extra.map(r=>`${esc(r.name)}: ${r.device_count} dispositivi`).join(' · ')}. Completa le associazioni dalle impostazioni dei dispositivi.</small><button class="text-button" data-route="devices">Associa</button></div>`:''}`;}
function roomsView(){return `${header('Stanze','Scegli un ambiente per gestire luci e riscaldamento.')}<div class="rooms-grid">${S.rooms.map(roomCard).join('')}</div>`;}
function scheduleButton(d){
  if(d.kind!=='socket'||d.model!=='Shelly Plug M Gen3')return '';
  return `<button type="button" class="compact-button plug-clock" data-schedule="${d.id}" aria-label="Orari ${esc(d.name)}">${icon('clock')}<span>Orari</span></button>`;
}
function plugTime(name,label,value){
  const [hour,minute]=value.split(':').map(Number);
  const options=(n,active)=>Array.from({length:n},(_,i)=>`<option ${i===active?'selected':''}>${String(i).padStart(2,'0')}</option>`).join('');
  return `<div class="plug-time"><strong>${label}</strong>
    <div><select aria-label="${label}, ore" name="${name}Hour">${options(24,hour)}</select>
    <span>:</span><select aria-label="${label}, minuti" name="${name}Minute">${options(60,minute)}</select></div></div>`;
}
function plugHint(f){
  const {startHour,startMinute,endHour,endMinute,enabled}=f.elements;
  const start=startHour.value+':'+startMinute.value,end=endHour.value+':'+endMinute.value;
  const valid=start!==end;
  f.querySelector('[type=submit]').disabled=!valid;
  f.querySelector('.plug-hint').textContent=!valid?'Scegli due orari diversi.':
    !enabled.checked?'Orari sospesi. Il comando manuale resta disponibile.':
    `Ogni giorno dalle ${start} alle ${end}${end<start?' del giorno successivo':''}.`;
  return {start,end,enabled:enabled.checked,rev:Number(f.dataset.rev)};
}
async function openPlugSchedule(id){
  const plug=S.devices.find(d=>d.id===id);
  if(!plug)return;
  modal(plug.name,'Programmazione sulla presa Shelly','<div id="plug-editor" role="status">Lettura degli orari…</div>');
  const editor=$('#plug-editor');
  try{
    const response=await fetch('/api/devices/'+id+'/schedule');
    const data=await response.json();
    if(!response.ok)throw Error(data.error);
    if(!editor.isConnected||!$('#dialog').open)return;
    editor.innerHTML=`<form data-form="plug-schedule" data-id="${id}" data-rev="${data.rev}">
      <label class="plug-enabled"><input type="checkbox" name="enabled" ${data.enabled?'checked':''}>Programmazione attiva</label>
      ${data.mixed?'<p class="amber">Una sola regola è attiva. Salva per attivare o sospendere entrambe.</p>':''}
      <div class="plug-times">${plugTime('start','Accensione',data.start)}${plugTime('end','Spegnimento',data.end)}</div>
      <p class="plug-hint"></p><small>Ora italiana. Il salvataggio non cambia lo stato attuale delle luci.</small>
      <p class="plug-error" role="alert"></p>
      <div class="form-actions"><button type="button" class="btn" data-action="close-dialog">Annulla</button>
        <button type="submit" class="btn primary">Salva orari</button></div>
    </form>`;
    plugHint(editor.querySelector('form'));
  }catch(err){
    editor.innerHTML=`<p class="plug-error">${esc(err.message||'Presa non raggiungibile.')}</p><button class="btn" data-schedule="${id}">Rileggi orari</button>`;
  }
}
async function savePlugSchedule(f){
  const data=plugHint(f);
  if(data.start===data.end)return;
  const id=f.dataset.id;
  for(const field of f.elements)field.disabled=true;
  f.querySelector('.plug-error').textContent='Salvataggio sulla presa…';
  try{
    const result=await api('devices/'+id+'/schedule',data);
    if(f.isConnected&&$('#dialog').open)$('#dialog').close();
    const name=S.devices.find(d=>d.id===id)?.name||'Presa';
    toast(name+' · '+(result.enabled?`Orari salvati ${result.start} – ${result.end}`:'Programmazione sospesa'));
  }catch(err){
    f.querySelector('.plug-error').textContent=err.message;
    f.querySelector('.form-actions').innerHTML=`<button type="button" class="btn" data-action="close-dialog">Chiudi</button>
      <button type="button" class="btn primary" data-schedule="${id}">Rileggi orari</button>`;
  }
}
function lightRow(d){const online=d.available,on=online&&d.state.on;return `<article class="device-row ${on?'is-on':''}"><span class="device-symbol">${icon(d.kind==='socket'?'plug':'bulb')}</span><div class="device-info"><h3>${esc(d.name)}</h3><p>${d.brand} · ${online?(on?'Accesa':'Spenta'):esc(age(d))}${d.kind==='dimmer'&&online&&on?` · ${d.state.brightness_percent}%`:''}</p></div><div class="device-control">${scheduleButton(d)}${d.kind==='dimmer'?`<button class="compact-button" data-detail="${d.id}" aria-label="Regola luminosità ${esc(d.name)}" ${!online?'disabled':''}>${d.state.brightness_percent??'—'}%</button>`:''}${!online&&d.controllable?`<button class="compact-button" data-explicit-on="${d.id}" data-value="true" ${busy.has(d.id)?'disabled':''}>Accendi</button><button class="compact-button" data-explicit-on="${d.id}" data-value="false" ${busy.has(d.id)?'disabled':''}>Spegni</button>`:`<span class="toggle-wrap"><button class="toggle" role="switch" aria-checked="${!!on}" aria-label="${on?'Spegni':'Accendi'} ${esc(d.name)}" data-toggle="${d.id}" ${!d.controllable||busy.has(d.id)?'disabled':''}></button></span>`}<button class="text-button" data-info="${d.id}" aria-label="Informazioni ${esc(d.name)}">${icon('info')}</button></div></article>`;}
function batteryStatus(d){
  const b=valveBattery(d);
  const label=b?.label||'N/D';
  const tone=!b?'':b.critical?'red':b.low?'amber':'green';
  return `<span class="valve-battery ${tone}" aria-label="Batteria ${b?label:'non disponibile'}">${b?icon(b.low?'battery':'batteryOk'):''}<span>${b?label:'Batteria N/D'}</span></span>`;
}
function climateCard(d){
  const state=d.available?d.state:{};
  const serial=esc(d.serial.slice(-4));
  return `<article class="panel climate-card">
    <div class="section-heading"><div><p class="brand-label">${esc(roomName(d.room))}</p>
      <h3>${isValve(d)?`Valvola · …${serial}`:d.kind==='sensor'?'Sensore ambiente':'Testa termostatica'}</h3></div>${badge(d)}</div>
    <div class="climate-main"><span class="number">${num(state.temperature_c,'°',1)}</span>
      <div class="humidity">${fmt(state.humidity_percent,0)}${Number.isFinite(state.humidity_percent)?'%':''}<small>Umidità</small></div></div>
    <div class="circuit-row"><span>${state.mode==='off'?'Riscaldamento spento':'Temperatura impostata'}</span>
      <strong>${Number.isFinite(state.setpoint_c)?fmt(state.setpoint_c)+'°':'—'}</strong></div>
    <div class="form-actions">${isValve(d)?batteryStatus(d):`<span class="serial">…${serial}</span>`}
      <button class="btn" data-detail="${d.id}" ${d.available?'':'disabled'}>${icon('temp')}Regola</button>
      <button class="btn quiet" data-info="${d.id}" aria-label="Informazioni termostato …${serial}">${icon('info')}</button></div>
  </article>`;
}
function shutterCard(d,compact=false){
const motion=d.available?d.state.active_direction:'unknown';
const status=!d.shutter_enabled?'Comandi non configurati':!d.available?'Stato non aggiornato':motion==='up'?'Alza attivo':motion==='down'?'Abbassa attivo':motion==='stopped'?'Comandi fermi':'Stato da verificare';
return `<article class="panel shutter-card">${compact?'':`<div class="section-heading"><div><p class="brand-label">${esc(roomName(d.room))}</p><h3>${esc(d.name)}</h3></div>${badge(d)}</div>`}<p class="shutter-status" aria-live="polite">${esc(status)}</p><div class="shutter-controls" role="group" aria-label="Comandi ${esc(d.name)}">${[['up','Alza','↑'],['down','Abbassa','↓']].map(([value,label,arrow])=>`<button type="button" class="shutter-button ${motion===value?'active':''}" data-shutter="${d.id}" data-value="${value}" aria-pressed="${motion===value}" aria-label="${label} ${esc(d.name)}, ripremi per fermare" ${!d.shutter_enabled?'disabled':''}><span class="shutter-arrow" aria-hidden="true">${arrow}</span><strong>${label}</strong><small>${!d.available?'Invia Stop':motion===value?'Premi per fermare':'Premi per '+(value==='up'?'alzare':'abbassare')}</small></button>`).join('')}</div>${compact?'':`<button class="text-button" data-info="${d.id}">Dettagli</button>`}</article>`;
}
function roomView(){
const r=S.rooms.find(r=>r.id===roomId);if(!r)return roomsView();
const all=ds(r.id),lights=all.filter(d=>['light','dimmer','socket'].includes(d.kind)),climate=all.filter(d=>['sensor','thermostat'].includes(d.kind)),blinds=all.filter(d=>d.kind==='blind');
const tabs=[['lights','Luci e prese',lights.length],['climate','Clima',climate.length],['blinds','Tapparelle',blinds.length]];
let content='';
if(roomTab==='lights')content=lights.length?`<div class="room-lights-grid">${lights.map(lightRow).join('')}</div>`:'<div class="empty-state">Nessuna luce o presa associata a questa stanza.</div>';
else if(roomTab==='climate')content=climate.length?`<div class="room-climate-grid">${climate.map(d=>climateCard(d)).join('')}</div>`:'<div class="empty-state">Nessun sensore o termostato associato.<br>La temperatura non viene stimata.</div>';
else content=blinds.length?`<div class="shutter-grid">${blinds.map(d=>shutterCard(d)).join('')}</div><p class="shutter-hint">Ripremi lo stesso pulsante per fermare. Arresto automatico dopo 90 secondi. La posizione non viene stimata.</p>`:'<div class="empty-state">Nessuna tapparella associata a questa stanza.</div>';
return `${header(r.name,`${r.zone?'Zona '+r.zone:'Zona elettrica da associare'} · ${all.length} dispositivi`,btn('Tutte le stanze','rooms','back'),'LA TUA CASA')}${alarm()}<div class="room-summary"><span class="room-summary-icon">${icon(r.icon)}</span><div><small>Temperatura ${r.climate_source==='sensor'?'ambiente':'misurata'}</small><strong>${fmt(r.temperature_c)}°<span>${r.humidity_percent!=null?fmt(r.humidity_percent,0)+'% umidità':'Nessun dato di umidità'}</span></strong></div>${climate.length?comfortButton(r):''}<div class="room-light-summary">${icon('bulb')}<span>${r.lights_total?`${r.lights_on} ${r.lights_on===1?'luce accesa':'luci accese'}${r.lights_unknown?' · '+r.lights_unknown+' stati da verificare':''}`:'Nessuna luce associata'}</span></div>${climate.length?`<button class="btn" data-room-tab="climate">${icon('temp')}Regola clima</button>`:''}</div>${submetersView(all.filter(d=>d.kind==='submeter'),true)}<div class="filters room-tabs">${tabs.map(([id,label,count])=>`<button class="filter ${roomTab===id?'active':''}" data-room-tab="${id}">${label} <span class="muted">${count}</span></button>`).join('')}</div>${content}`;
}
function climateView(){
  const devices=S.devices.filter(d=>['sensor','thermostat'].includes(d.kind));
  const order=S.rooms.map(r=>r.id);
  devices.sort((a,b)=>order.indexOf(a.room)-order.indexOf(b.room));
  return `<div class="climate-overview">${devices.map(d=>climateCard(d)).join('')}</div>`;
}
function chart(){const h=S.history;if(h.length<2)return '<div class="chart"><div class="chart-empty">Raccolta dei primi campioni in corso.<br>Qui vedrai solo letture reali dei misuratori.</div></div>';const end=S.at,start=Math.max(end-1800,h[0][0]),span=Math.max(60,end-start),max=Math.max(500,...h.map(x=>x[1]))*1.1;let lines=[],line=[];for(let i=0;i<h.length;i++){const [at,w]=h[i];if(i&&at-h[i-1][0]>20){if(line.length)lines.push(line);line=[];}line.push(`${((at-start)/span*900).toFixed(1)},${(135-w/max*125).toFixed(1)}`);}if(line.length)lines.push(line);return `<div class="chart"><svg viewBox="0 0 900 155" preserveAspectRatio="none" role="img" aria-label="Potenza di casa, campioni reali degli ultimi trenta minuti"><path d="M0 10H900M0 73H900M0 135H900" stroke="#303a44" stroke-width="1" stroke-dasharray="3 6"/>${lines.map(l=>`<polyline points="${l.join(' ')}" fill="none" stroke="#69b5ff" stroke-width="2.5" vector-effect="non-scaling-stroke"/>`).join('')}</svg></div><div class="chart-labels"><span>${new Date(h[0][0]*1000).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'})}</span><span>Scala 0–${watt(max)}</span><span>Adesso</span></div>`;}
function energyLiveView(){
  const e=S.energy,meters=S.devices.filter(d=>d.kind==='meter');
  return `<div class="energy-layout energy-overview">
    <section class="panel energy-total">
      <div class="compact-card-heading"><div>${icon('energy')}<h2>Assorbimento totale</h2></div>
        <span class="pill ${e.complete?'online':'warning'}">${e.complete?'Lettura locale':'Dati incompleti'}</span>
      </div>
      <div class="energy-headline">
        <span class="number">${num(e.total_w==null?null:e.total_w/1000,'kW',2)}</span>
        <div class="energy-limits"><span>Limite <strong>${watt(e.limit_w)}</strong></span>
          <span>${e.margin_w!=null&&e.margin_w<0?'Oltre il limite':'Margine'} <strong class="${e.status==='alarm'?'red':''}">${watt(e.margin_w==null?null:Math.abs(e.margin_w))}</strong></span></div>
      </div>
      <div class="meter-track ${e.status}"><div class="fill" style="width:${e.total_w==null?0:Math.min(100,Math.max(0,e.total_w/e.limit_w*100))}%"></div></div>
      <div class="energy-graph-heading"><h3>Andamento</h3><span>Ultimi 30 minuti</span></div>${chart()}
    </section>
    <section class="panel energy-zones">
      <div class="compact-card-heading"><div>${icon('grid')}<h2>Zone elettriche</h2></div></div>
      ${[1,2].map(zone=>{
        const group=meters.filter(d=>d.zone===zone);
        const valid=group.length===2&&group.every(d=>d.available&&Number.isFinite(d.state.power_w));
        return `<section class="energy-zone">
          <div class="energy-zone-heading"><h3>Zona ${zone}</h3><strong>${valid?watt(group.reduce((sum,d)=>sum+d.state.power_w,0)):'—'}</strong></div>
          ${group.map(d=>`<div class="energy-circuit"><div><strong>${esc(d.circuit)}</strong><small>${d.available&&Number.isFinite(d.state.energy_kwh)?fmt(d.state.energy_kwh,2)+' kWh cumulati':d.available?'Energia non disponibile':esc(age(d))}</small></div>
            <strong>${d.available?watt(d.state.power_w):'—'}</strong></div>`).join('')}
        </section>`;
      }).join('')}
    </section>
  </div>`;
}
function energySecondary(){
  const meters=S.devices.filter(d=>d.kind==='submeter'),zones=unusualEnergyZones();
  return `<div class="energy-secondary">
    ${meters.length?`<section class="panel energy-meters" aria-label="Apparecchi">
      <div class="compact-card-heading"><div>${icon('plug')}<h2>Apparecchi</h2></div></div>
      <div class="energy-meter-list">${meters.map(d=>`<button class="btn energy-meter" data-info="${esc(d.id)}" aria-label="Consumi: ${esc(d.name)}">
        <span>${esc(d.name)}</span><strong>${d.available?watt(d.state.power_w):'—'}</strong>${icon('chevron')}
      </button>`).join('')}</div>
    </section>`:''}
    ${S.insights?`<button class="panel compact-result energy-insights" data-action="energy-insights">
      <span><strong>Avvisi sui consumi</strong>${zones.length?`<small>Da verificare · ${esc(zones.map(z=>'Zona '+z).join(', '))}</small>`:''}</span>${icon('chevron')}
    </button>`:''}
  </div>`;
}


function submeterFields(d) {
  const reading = d.available ? d.state : {};
  const relay = typeof reading.relay_on === 'boolean' ? (reading.relay_on ? 'Acceso' : 'Spento') : '—';
  return details([
    ['Potenza attuale', watt(reading.power_w)],
    ['Energia cumulata', Number.isFinite(reading.energy_kwh) ? fmt(reading.energy_kwh, 2)+' kWh' : '—'],
    ['Relè', relay],
  ]);
}

function boilerControls(device) {
  const disabled = !device.controllable || busy.has(device.id) || S.scenes?.active || S.scenes?.stopping;
  return `<div class="form-actions" role="group" aria-label="Comandi ${esc(device.name)}">
    <button class="btn primary" data-explicit-on="${device.id}" data-value="true" ${disabled?'disabled':''}>Accendi</button>
    <button class="btn" data-explicit-on="${device.id}" data-value="false" ${disabled?'disabled':''}>Spegni</button>
  </div>`;
}

function submetersView(meters, showControls=false) {
  if (!meters.length) return '';
  return `<section class="submeter-section" aria-label="Consumi dei singoli apparecchi">
    <h2>${showControls?'Apparecchi della stanza':'Consumi dei singoli apparecchi'}</h2>
    ${showControls?'':'<p class="page-description">Il totale di casa è calcolato dai misuratori di zona.</p>'}
    <div class="appliance-grid">${meters.map(d => `<article class="panel appliance-card">
      <div class="section-heading"><div><small>${esc(roomName(d.room))}</small><h3>${esc(d.name)}</h3></div>${badge(d)}</div>
      ${submeterFields(d)}
      ${showControls&&d.boiler_control?boilerControls(d):''}
    </article>`).join('')}</div>
  </section>`;
}
function devicesView(){const brands=['Tutti','BTicino','Sonoff','Tado','Shelly','Da associare','Luci accese'];const all=S.devices.filter(d=>deviceFilter==='Tutti'||d.brand===deviceFilter||deviceFilter==='Da associare'&&['da-associare','camera-da-letto'].includes(d.room)||deviceFilter==='Luci accese'&&['light','dimmer'].includes(d.kind)&&d.available&&d.state.on);return `${header('Dispositivi','Inventario locale, collegamenti e associazioni alle stanze.',btn('Elettrodomestici','appliances','devices'))}<div class="filters">${brands.map(b=>`<button class="filter ${deviceFilter===b?'active':''}" data-filter="${b}">${b}</button>`).join('')}</div><div class="table-wrap"><table class="inventory-table"><thead><tr><th>Dispositivo</th><th>Stanza / zona</th><th class="model-col">Marca</th><th>Collegamento</th><th></th></tr></thead><tbody>${all.map(d=>`<tr><td>${esc(d.name)}<small>${esc(d.model)} · …${d.serial.slice(-4)}</small></td><td>${d.kind==='meter'?'Zona '+d.zone:esc(roomName(d.room))}</td><td class="model-col">${d.brand}</td><td>${badge(d)}</td><td><button class="btn" data-info="${d.id}">Dettagli</button></td></tr>`).join('')}</tbody></table>${!all.length?'<div class="empty-state">Nessun dispositivo per questo filtro.</div>':''}</div>`;}
const settingsTabs=[['general','grid','Pannello'],['energy','energy','Energia e allarmi'],['network','wifi','Rete'],['integrations','devices','Collegamenti'],['rooms','home','Stanze e zone'],['firmware','devices','Firmware dispositivi'],['maintenance','info','Backup e accesso'],['updates','refresh','Aggiornamenti']];
function settingRow(title,description,control){return `<div class="setting-row"><div class="setting-copy"><strong>${title}</strong><small>${description}</small></div>${control}</div>`;}
function standbyScheduleForm(){
  const {start,end}=S.standby_schedule||defaultStandbySchedule;
  return `<form data-form="standby-schedule" aria-labelledby="standby-heading">
    <div class="panel standby-settings">
      <h3 id="standby-heading">Fascia solo orologio</h3>
      <p>Durante questa fascia lo screensaver mostra solo l’ora. Fuori fascia mostra luna e meteo. Orari italiani.</p>
      <div class="standby-hours">
        <label class="field">Dalle<input name="start" type="time" value="${esc(start)}" required></label>
        <label class="field">Alle<input name="end" type="time" value="${esc(end)}" required></label>
        <button class="btn primary" type="submit">Salva fascia oraria</button>
      </div>
    </div>
  </form>`;
}
function boolInput(key){return `<span class="toggle-wrap"><button type="button" class="toggle" role="switch" aria-checked="${S.settings[key]}" data-setting-toggle="${key}" aria-label="${key==='audio_enabled'?'Avvisi acustici':'Standby automatico'}"></button><input type="hidden" name="${key}" value="${S.settings[key]}"></span>`;}
let requestingNetwork=false;
function connectionButton(ready){
  const n=S.network;
  const trouble=n.status==='offline'||['dns','unreachable','error','offline'].includes(n.internet);
  const title=n.status==='offline'?'Rete assente':trouble?'Verifica Internet':
      ready===4?'Casa connessa':ready+'/4 collegamenti locali';
  return `<button type="button" class="connection network-link ${trouble||ready<4?'waiting':''}" data-action="network-check"
    aria-label="${title}. Verifica connessione Internet">${icon('wifi')}${title}</button>`;
}
async function checkNetwork(){
  if(requestingNetwork)return;
  settingsTab='network';
  networkPromptShown=true;
  requestingNetwork=true;
  navigate('settings');
  try{
    await api('network/check',{},AbortSignal.timeout(6000));
    S.network.checking=true;
  }catch{toast('Verifica non avviata. Controlla il servizio Casa Control e riprova.');}
  finally{requestingNetwork=false;render();poll();}
}
function networkView(){
  const n=S.network, local=n.status==='online', checking=requestingNetwork||n.checking;
  const count=S.devices.filter(d=>d.available).length;
  const connection=n.interface==='wlan0'?'Wi-Fi':n.interface==='eth0'?'Ethernet':n.interface;
  const tested=n.tested_at?new Date(n.tested_at*1000).toLocaleTimeString('it-IT'):'';
  const internet=({online:'Connesso',dns:'Errore DNS',unreachable:'Nessuna risposta',offline:'Rete assente',error:'Verifica fallita'})[n.internet]||'In attesa';
  const hint=checking?'Controllo della rete e dei servizi Internet in corso…':
    !local?({disabled:'Wi-Fi disattivato. Riattivalo nelle impostazioni di rete.',manual:'Apri le impostazioni di rete e verifica il profilo Wi-Fi.',retry:'Riconnessione Wi-Fi richiesta. Attendo un indirizzo IP.',scan:'Ricerca delle reti Wi-Fi in corso.'})[n.wifi]||'Attendo la rete di casa. Il pannello riprova automaticamente.':
    n.internet==='dns'?'I nomi dei servizi Internet non vengono risolti. Controlla il DNS del router.':
    n.internet==='unreachable'?'I servizi Internet non rispondono. Le letture locali proseguono.':
    n.internet==='error'?'Controllo interrotto. Il pannello riproverà automaticamente.':
    n.internet!=='online'?'Verifica della connessione in corso…':
    !count&&S.devices.length?'Internet funziona. Attendo nuove letture dai dispositivi di casa.':
    n.router===false?'Internet funziona. Il router non ha risposto al ping.':
    count<S.devices.length?'Alcuni dispositivi non hanno ancora inviato una lettura aggiornata.':'Connessione attiva e letture aggiornate.';
  function row(ic,label,detail,value,ok){
    return `<div class="net-row">${icon(ic)}<div><strong>${label}</strong><small>${esc(detail)}</small></div><span class="pill ${ok?'online':'warning'}">${esc(value)}</span></div>`;
  }
  return `<div class="net-heading"><div><h2>Stato della rete</h2><small>${esc(n.hostname||'Casa Control')}${tested?' · Verifica delle '+tested:''}</small></div>
    <button type="button" class="btn primary" data-action="network-check" ${checking?'disabled':''}>${icon('refresh')}${checking?'Verifica in corso…':'Verifica connessione Internet'}</button></div>
    <div class="panel net-list">
    ${row('wifi','Rete locale',local?connection+' · '+n.ipv4:'Wi-Fi o Ethernet',local?'IP assegnato':'Senza IP',local)}
    ${row('home','Router',n.gateway||'Nessun indirizzo',n.router===true?'Raggiungibile':n.router===false?'Ping senza risposta':'Da verificare',n.router===true)}
    ${row('refresh','Internet','Risoluzione DNS e connessione HTTPS',internet,n.internet==='online')}
    ${row('devices','Dispositivi di casa','Letture locali aggiornate',count+' su '+S.devices.length,count>0&&count===S.devices.length)}
    </div><p class="net-hint" role="status">${hint}</p>
    <div class="net-actions">${btn('Apri impostazioni di rete','network-open','wifi')}<button class="btn quiet" data-settings-tab="integrations">Collegamenti di casa</button></div>`;
}
function settingsContent(){if(settingsTab==='firmware')return firmwareView();if(settingsTab==='maintenance')return maintenanceView();const s=S.settings;if(settingsTab==='general')return `<h2>Il tuo pannello</h2><p>Preferenze dedicate a Casa Control. Il monitor energia originale mantiene le sue impostazioni.</p><form data-form="general"><div class="panel">${settingRow('Nome del pannello','Il nome che compare nella navigazione.',`<label class="sr-only" for="panel-name">Nome pannello</label><input id="panel-name" name="panel_name" type="text" value="${esc(s.panel_name)}" maxlength="30" required>`)}${settingRow('Standby automatico','Si attiva dopo il tempo di inattività. Tocca lo schermo per tornare alla casa.',boolInput('standby_enabled'))}${settingRow('Attesa prima dello standby','Il monitoraggio e gli avvisi continuano a funzionare.',`<select name="standby_seconds" aria-label="Attesa standby">${[30,60,120,300,600].map(n=>`<option value="${n}" ${s.standby_seconds===n?'selected':''}>${n<60?n+' secondi':n/60+' minuti'}</option>`).join('')}</select>`)}</div><div class="form-actions"><button class="btn primary" type="submit">Salva preferenze</button></div></form>${standbyScheduleForm()}<div class="alert">Il monitoraggio della casa continua durante lo standby. Il display resta acceso.</div>`;
if(settingsTab==='energy')return `<h2>Energia e allarmi</h2><p>Soglie del secondo pannello, indipendenti dal monitor ESP32.</p><form data-form="energy"><div class="panel">${settingRow('Limite di potenza','Superato questo valore, il pannello segnala il sovraccarico.',`<input type="number" name="limit_w" aria-label="Limite in watt" min="500" max="20000" step="50" value="${s.limit_w}" required>`)}${settingRow('Preavviso','Avviso prima del superamento, in watt.',`<input type="number" name="warning_w" aria-label="Preavviso in watt" min="100" max="19950" step="50" value="${s.warning_w}" required>`)}${settingRow('Margine di rientro','L’allarme rientra sotto il limite meno questo margine.',`<input type="number" name="hysteresis_w" aria-label="Margine di rientro in watt" min="50" max="2000" step="50" value="${s.hysteresis_w}" required>`)}${settingRow('Avviso acustico','Richiede l’audio autorizzato dal browser. L’avviso visivo resta sempre attivo.',boolInput('audio_enabled'))}${settingRow('Distacco automatico dei carichi','Richiede il collaudo del comando dei carichi. Le associazioni per la lettura dei consumi sono già disponibili.',`<span class="pill warning">Non attivo</span>`)}</div><div class="form-actions">${btn('Prova suono','sound','sound')}<button class="btn primary" type="submit">Salva soglie</button></div></form>`;
if(settingsTab==='network')return networkView();
if(settingsTab==='integrations')return `<h2>Collegamenti di casa</h2><p>Le chiavi dei dispositivi rimangono sul computer che esegue Casa Control. Nessuna credenziale viene mostrata nel pannello.</p><div class="panel connection-list">${Object.entries(S.providers).map(([brand,p])=>`<div class="connection-row"><span class="provider-letter">${brand.slice(0,1)}</span><div><strong>${brand}</strong><small>${brand==='BTicino'?'Gateway K4500C · HomeKit IP':brand==='Sonoff'?'eWeLink · chiavi LAN locali':brand==='Tado'?'Radioricevitore X · Matter / Thread':'Due Shelly EM · API locali'}<br>${esc(p.message)}</small></div><span class="pill ${p.status==='online'?'online':'warning'}">${p.status==='online'?'Collegato':p.status==='waiting'?'Collegamento…':'Da verificare'}</span></div>`).join('')}</div><p class="page-description">I dispositivi ritentano automaticamente le letture. Per nuovi abbinamenti Matter o HomeKit serve la procedura guidata di associazione.</p>`;
if(settingsTab==='rooms')return `<h2>Stanze e zone elettriche</h2><p>La zona descrive il circuito di misura. Non attribuisce una quota stimata di potenza alla stanza.</p><div class="panel">${S.rooms.filter(r=>r.id!=='da-associare').map(r=>settingRow(esc(r.name),`${r.device_count} dispositivi associati`,`<select data-room-zone="${r.id}" aria-label="Zona elettrica ${esc(r.name)}"><option value="" ${!r.zone?'selected':''}>Da assegnare</option><option value="1" ${r.zone===1?'selected':''}>Zona 1</option><option value="2" ${r.zone===2?'selected':''}>Zona 2</option></select>`)).join('')}</div><div class="form-actions">${btn('Associa dispositivi alle stanze','devices','devices')}</div>`;
return `<h2>Software e aggiornamenti</h2><p>Casa Control è un progetto distinto dal firmware del monitor energia.</p><div class="panel"><div class="details-grid"><div class="detail-item"><small>Versione</small><strong>Casa Control ${S.version}</strong></div><div class="detail-item"><small>Ambiente</small><strong>${S.network.platform==='Linux'?'Raspberry Pi · pannello autonomo':'Mac · sviluppo locale'}</strong></div><div class="detail-item"><small>Canale Raspberry</small><strong>${S.updates?.enabled?'Configurato · ogni 5 minuti':'Da attivare sul Raspberry'}</strong></div><div class="detail-item"><small>Repository</small><strong>carlomicheluzzi/casa-monitor</strong></div></div>${btn('Controlla release Casa Control','update-check','refresh')}<p id="update-result" class="page-description">${esc(updateMessage||S.updates?.message||'Controlla la disponibilità di una release firmata.')}</p></div><div class="alert">Il Raspberry scarica le release firmate di Casa Control e conserva abbinamenti e preferenze. L’installazione attende le tapparelle ferme. Se il nuovo servizio non parte, torna alla versione precedente. Il canale automatico richiede una prima attivazione sul Raspberry.</div>`;
}
function settingsView(){return `${header('Impostazioni','Il pannello, i collegamenti e le preferenze di casa.')}<div class="settings-layout"><nav class="settings-menu" aria-label="Sezioni impostazioni">${settingsTabs.map(([id,ic,label])=>`<button class="settings-tab ${settingsTab===id?'active':''}" data-settings-tab="${id}">${icon(ic)}${label}</button>`).join('')}</nav><section class="settings-body">${settingsContent()}</section></div>`;}
const overviewTitles={departure:'Prima di uscire',scenes:'Scenari',climate:'Clima di casa',energy:'Energia'};
function overviewTopbar(){
  const alert=(route==='climate'?batteryButton():'')+energyAlertButton();
  if(route==='energy')return `<h1>${overviewTitles.energy}</h1><div class="compact-top-actions">${alert}${energyTabs()}${btn('Soglie','energy-settings','settings')}</div>`;
  const other=route==='departure'?btn('Scenari','scenes','grid'):route==='scenes'?btn('Prima di uscire','departure','door'):'';
  const pending=route==='departure'?S.departure?.unconfirmed?.length:0;
  const results=pending?`<button class="btn departure-results" data-action="departure-results" aria-label="Ultima uscita, ${pending} da verificare" title="Ultima uscita, ${pending} da verificare" aria-haspopup="dialog">${icon('warning')}</button>`:'';
  return `<h1>${overviewTitles[route]}</h1><div class="compact-top-actions">${alert}${results}${other}${btn('Torna alla casa','home','back')}</div>`;
}


function render(force=false){if(!S)return;document.body.dataset.view=route;$('#sidebar').innerHTML=`<button class="brand" data-route="home" aria-label="Casa Control, panoramica">${icon('home')}</button>${nav.map(([id,ic,label])=>`<button class="nav-button ${route===id||route==='room'&&id==='rooms'||route==='appliances'&&id==='devices'?'active':''} ${id==='settings'?'nav-bottom':''}" data-route="${id}" ${route===id?'aria-current="page"':''}>${icon(ic)}<span>${label}</span></button>`).join('')}<span class="sidebar-version">v${S.version}</span>`;const ready=Object.values(S.providers).filter(p=>p.status==='online').length;const alertFocused=document.activeElement?.id==='energy-alert-button';const batteryFocused=document.activeElement?.dataset.action==='battery-alert';$('#topbar').innerHTML=overviewTitles[route]?overviewTopbar():`<div class="identity"><strong>${esc(S.settings.panel_name)}</strong><span>Il controllo di casa</span></div><div class="top-tools">${route==='home'?batteryButton()+energyAlertButton():''}${connectionButton(ready)}<time class="clock">${new Date().toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'})}</time><button class="icon-button" data-action="sleep" aria-label="Metti il pannello in standby">${icon('moon')}</button><button class="icon-button fullscreen-button" data-action="fullscreen" aria-label="Schermo intero">${icon('expand')}</button></div>`;if(batteryFocused)($('[data-action=battery-alert]')||$('#main')).focus({preventScroll:true});if(alertFocused)($('#energy-alert-button')||$('#main')).focus({preventScroll:true});
const announcement=$('#energy-alert-announcement');
const alertMessage=(route==='home'||overviewTitles[route])&&S.energy.status==='alarm'?'Allarme potenza attivo. Apri Avvisi energia per i dettagli.':'';
if(announcement.textContent!==alertMessage)announcement.textContent=alertMessage;
const batteryList=$('#dialog[open] #battery-details');
if(batteryList)batteryList.innerHTML=batteryDetails();
const alertDetails=$('#dialog[open] #energy-alert-details');
if(alertDetails)alertDetails.innerHTML=energyAlertDetails();
const chart=$('#dialog[open] #comfort-chart');
if(chart){
  const room=S.rooms.find(r=>r.id===chart.closest('form').dataset.id);
  if(room)chart.innerHTML=comfortChart(room,comfortValues(chart.closest('form')));
}
const jobDetails=$('#dialog[open] #compact-scene-job');
if(jobDetails)jobDetails.innerHTML=sceneJobDetails(currentSceneJob());
$('#footer').innerHTML=`<div class="footer-providers">${Object.entries(S.providers).map(([b,p])=>`<span><i class="dot ${p.status==='online'?'green':'amber'}"></i>${b}</span>`).join('')}</div><span>Casa Control · collegamenti locali · ${S.devices.length} elementi</span>`;
if(force||(!$('#dialog').open&&!document.activeElement?.matches('input, select, textarea')&&!$('#main form[data-dirty=true]'))){$('#main').innerHTML=({home:homeView,rooms:roomsView,room:roomView,climate:climateView,energy:energyView,devices:devicesView,appliances:appliancesView,settings:settingsView,scenes:scenesView,departure:departureView}[route]||homeView)();}document.title=`${route==='room'?roomName(roomId):overviewTitles[route]||nav.find(n=>n[0]===route)?.[2]||(route==='scenes'?'Scenari':route==='appliances'?'Elettrodomestici':'Casa')} · Casa Control`;}
function navigate(next,room){if(room){roomId=room;roomTab='lights';route='room';}else route=next;lastInteraction=Date.now();history.replaceState(null,'',room?'#room/'+room:'#'+route);render(true);window.scrollTo(0,0);$('#main').focus({preventScroll:true});}
async function poll(){if(fetching)return;fetching=true;try{const r=await fetch('/api/state',{signal:AbortSignal.timeout(7000)});if(!r.ok)throw Error();const next=await r.json();if(S&&S.version!==next.version){location.reload();return;}S=next;ambientFailure=false;render();if(sleeping)renderAmbient();if(!networkPromptShown&&route==='home'&&S.network.status==='offline'&&Date.now()-startedAt>15000){networkPromptShown=true;settingsTab='network';navigate('settings');toast('Nessuna rete locale disponibile. Collega il pannello alla rete di casa.');}if(S.energy.status==='alarm'){wake();if(S.settings.audio_enabled&&Date.now()-lastAlarmSound>15000){sound();lastAlarmSound=Date.now();}}}catch{if(!S)$('#main').innerHTML='<div class="empty-state">Servizio locale non disponibile.<br>Il pannello riproverà automaticamente a collegarsi al servizio Casa Control.</div>';else{ambientFailure=true;S.network={status:'waiting',platform:S.network.platform,internet:'error'};if(sleeping)renderAmbient();for(const d of S.devices){d.available=false;d.controllable=false;d.error='Servizio locale non raggiungibile';}for(const p of Object.values(S.providers)){p.status='offline';p.message='Servizio locale non raggiungibile';}S.energy.total_w=null;S.energy.complete=false;S.energy.margin_w=null;render();const connection=$('.connection');if(connection)connection.textContent='Servizio locale non raggiungibile';}}finally{fetching=false;}}
async function send(did,action,value){if(busy.has(did))return false;busy.add(did);try{const r=await api(`devices/${did}/command`,{action,value});toast(r.message);await poll();return true;}catch(e){toast(e.message);return false;}finally{busy.delete(did);render();}}
function modal(title,subtitle,body){$('#dialog').innerHTML=`<div class="dialog-heading"><h2 id="dialog-title">${esc(title)}</h2><button class="icon-button" data-action="close-dialog" aria-label="Chiudi">${icon('close')}</button></div>${subtitle?`<p class="dialog-subtitle">${esc(subtitle)}</p>`:''}${body}`;if(!$('#dialog').open)$('#dialog').showModal();}
function deviceInfo(did){const d=S.devices.find(d=>d.id===did);if(!d)return;if(d.kind==='submeter')return modal(d.name,`${d.model} · ${roomName(d.room)}`,submeterFields(d)+`<p class="dialog-note">${esc(age(d))}</p>`);const state=d.kind==='meter'?watt(d.available?d.state.power_w:null):['sensor','thermostat'].includes(d.kind)?`${fmt(d.available?d.state.temperature_c:null)} °C`:d.kind==='blind'?'Posizione non verificata':d.available?(d.state.on?'Accesa':'Spenta'):'Non disponibile';modal(d.name,`${d.brand} · ${d.model}`,`${d.kind==='blind'?shutterCard(d,true):''}<div class="details-grid">${[['Numero di serie',d.serial],['Collegamento',d.brand==='Tado'?'Matter su Thread':d.brand==='BTicino'?'HomeKit in LAN':'API in LAN'],['Stato',state],['Aggiornamento',age(d)],...(isValve(d)?[['Batteria',valveBattery(d)?.label||'Non disponibile']]:[])].map(([k,v])=>`<div class="detail-item"><small>${k}</small><strong>${esc(v)}</strong></div>`).join('')}</div>${d.kind!=='meter'?`<form data-form="assignment" data-id="${d.id}"><label class="field">Nome<input name="name" maxlength="60" value="${esc(d.name)}" required></label><label class="field">Stanza<select name="room">${S.room_options.map(r=>`<option value="${r.id}" ${r.id===d.room?'selected':''}>${esc(r.name)}</option>`).join('')}</select></label><div class="form-actions"><button class="btn primary" type="submit">Salva associazione</button></div></form>`:'<p class="dialog-note">Misuratore di zona: i canali restano distinti da quelli degli apparecchi.</p>'}`);}
function detail(did){const d=S.devices.find(d=>d.id===did);if(!d||!d.available)return toast('Attendi una lettura aggiornata.');if(d.kind==='dimmer'){modal(d.name,'Regola la luminosità e conferma per applicarla.',`<form data-form="brightness" data-id="${d.id}"><label class="dim-label" for="brightness">Luminosità <strong id="brightness-value">${d.state.brightness_percent??42}%</strong></label><input id="brightness" type="range" name="brightness" min="1" max="100" value="${d.state.brightness_percent||42}"><p class="dialog-note">${d.state.on?'La luce è accesa.':'La luce è spenta: regolare la luminosità può accenderla.'}</p><div class="form-actions"><button class="btn primary" type="submit">Applica luminosità</button></div></form>`);return;}
modal(`${roomName(d.room)} · ${d.kind==='sensor'?'sensore ambiente':'testa …'+d.serial.slice(-4)}`,'Tado X · controllo del singolo dispositivo',`<div class="dialog-reading"><div><small>Temperatura misurata</small><span class="number">${num(d.state.temperature_c,'°C')}</span></div><div><small>Umidità</small><strong>${fmt(d.state.humidity_percent,0)}%</strong></div></div><form data-form="setpoint" data-id="${d.id}"><small>Temperatura desiderata</small><div class="setpoint"><button class="stepper" type="button" data-step="-0.5" aria-label="Diminuisci temperatura">−</button><strong class="target-value">${fmt(d.state.setpoint_c??20)}°</strong><button class="stepper" type="button" data-step="0.5" aria-label="Aumenta temperatura">+</button><input name="target" type="hidden" value="${d.state.setpoint_c??20}"></div><button class="btn primary" type="submit" style="width:100%">Imposta temperatura</button></form><div class="setting-row" style="margin-top:18px"><div class="setting-copy"><strong>Riscaldamento ${d.state.mode==='off'?'spento':'attivo'}</strong><small>Il setpoint e l’accensione si regolano separatamente.</small></div><button class="btn" data-mode="${d.id}" data-value="${d.state.mode==='off'?'heat':'off'}">${d.state.mode==='off'?'Attiva':'Spegni'}</button></div><p class="dialog-note">La regolazione è manuale. Le programmazioni e il loro eventuale ripristino si gestiscono nell’app Tado.</p>`);}
function sleep(){if($('#dialog').open)return;$('#standby').hidden=false;sleeping=true;renderAmbient(true);$('#standby').focus();}
function wake(){if(!sleeping)return;$('#standby').hidden=true;sleeping=false;lastInteraction=Date.now();$('#main').focus({preventScroll:true});}
function sound(){if(!audioContext)return;try{for(let i=0;i<2;i++){const osc=audioContext.createOscillator(),gain=audioContext.createGain(),t=audioContext.currentTime+i*.22;osc.connect(gain);gain.connect(audioContext.destination);osc.frequency.value=1100;gain.gain.setValueAtTime(.12,t);gain.gain.exponentialRampToValueAtTime(.001,t+.15);osc.start(t);osc.stop(t+.16);}}catch{}}
function unlockAudio(){try{if(!audioContext)audioContext=new(window.AudioContext||window.webkitAudioContext)();if(audioContext.state==='suspended')audioContext.resume();}catch{}}
document.addEventListener('pointerdown',()=>{lastInteraction=Date.now();unlockAudio();},{passive:true});document.addEventListener('keydown',()=>{lastInteraction=Date.now();if(sleeping)wake();});$('#standby').addEventListener('click',e=>{e.stopPropagation();if(e.target.closest('a'))return;e.preventDefault();wake();});
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b||b.disabled||b.closest('#standby'))return;if(b.dataset.schedule)return openPlugSchedule(b.dataset.schedule);if(b.dataset.heating)return heatingAction(b);if(b.dataset.roomTab){roomTab=b.dataset.roomTab;render(true);return;}if(b.dataset.room)return navigate('room',b.dataset.room);if(b.dataset.route)return navigate(b.dataset.route);if(b.dataset.filter){deviceFilter=b.dataset.filter;render(true);return;}if(b.dataset.settingsTab){settingsTab=b.dataset.settingsTab;render(true);return;}if(b.dataset.shutter){const d=S.devices.find(d=>d.id===b.dataset.shutter);return send(d.id,'shutter',!d.available||d.state.active_direction===b.dataset.value?'stop':b.dataset.value);}if(b.dataset.info)return deviceInfo(b.dataset.info);if(b.dataset.detail)return detail(b.dataset.detail);if(b.dataset.explicitOn){b.disabled=true;return send(b.dataset.explicitOn,'on',b.dataset.value==='true');}if(b.dataset.toggle){const d=S.devices.find(d=>d.id===b.dataset.toggle);b.disabled=true;return send(d.id,'on',!d.state.on);}if(b.dataset.step){const el=$('#dialog input[name=target]'),value=Math.min(30,Math.max(5,Number(el.value)+Number(b.dataset.step)));el.value=value;$('.target-value').textContent=fmt(value)+'°';return;}if(b.dataset.mode){b.disabled=true;const ok=await send(b.dataset.mode,'mode',b.dataset.value);if(ok)$('#dialog').close();else b.disabled=false;return;}if(b.dataset.settingToggle){const key=b.dataset.settingToggle,next=b.getAttribute('aria-checked')!=='true';b.setAttribute('aria-checked',String(next));const form=b.closest('form');form.querySelector(`input[name="${key}"]`).value=String(next);form.dataset.dirty='true';return;}const action=b.dataset.action;if(!action)return;
if(action==='network-check')return checkNetwork();
if(['comfort','comfort-step','comfort-reset'].includes(action))return comfortAction(action,b);
if(b.dataset.departureGroup)return openDepartureDetails(b.dataset.departureGroup);
if(action==='departure-results')return openDepartureDetails();
if(action==='scene-results')return modal('Esito scenario','',`<div id="compact-scene-job">${sceneJobDetails(currentSceneJob())}</div>`);
if(action==='energy-insights')return modal('Avvisi energia','',insightsView());
if(action==='energy-history-help')return modal('Copertura dello storico','',`<p class="compact-note">${esc(energyReport?.note||'')} Il trattino indica un dato mancante.</p>`);
if(action==='scenes'||action==='departure'||nav.some(n=>n[0]===action))return navigate(action);
if(action==='battery-alert')return modal('Valvole da ricaricare','Stato della batteria comunicato dalle valvole tado°.',`<div id="battery-details">${batteryDetails()}</div>`);
if(action==='energy-alert')return openEnergyAlert();
if(action==='energy-alert-open-page'){$('#dialog').close();energyMode='live';return navigate('energy');}
if(action==='close-dialog')return $('#dialog').close();if(action==='sleep')return sleep();if(action==='fullscreen'){try{document.fullscreenElement?await document.exitFullscreen():await document.documentElement.requestFullscreen();}catch{toast('Schermo intero non disponibile in questa finestra.');}return;}if(action==='lights'){deviceFilter='Luci accese';return navigate('devices');}if(action==='energy-settings'){settingsTab='energy';return navigate('settings');}if(action==='sound'){unlockAudio();sound();return toast('Due segnali brevi. Verifica anche il volume e gli altoparlanti del display.');}if(action==='network-open'||action==='update-check'){b.disabled=true;try{const r=await api(action==='network-open'?'network/open':'updates/check',{});if(action==='update-check'){updateMessage=r.message;$('#update-result').textContent=r.message;}else toast(r.message);}catch(e){toast(e.message);}b.disabled=false;}});
document.addEventListener('input',e=>{const form=e.target.closest('form');if(form&&$('#main').contains(form))form.dataset.dirty='true';if(e.target.id==='brightness')$('#brightness-value').textContent=e.target.value+'%';});
document.addEventListener('change',async e=>{const form=e.target.closest('form');if(form&&$('#main').contains(form))form.dataset.dirty='true';if(form?.dataset.form==='plug-schedule')return plugHint(form);const rid=e.target.dataset.roomZone;if(rid){try{await api(`rooms/${rid}`,{zone:e.target.value?Number(e.target.value):null});toast('Zona della stanza salvata.');await poll();}catch(err){toast(err.message);}}});
document.addEventListener('submit',async e=>{const f=e.target;if(!f.dataset.form)return;e.preventDefault();if(f.dataset.form==='plug-schedule')return savePlugSchedule(f);const button=f.querySelector('button[type=submit]');button.disabled=true;const data=Object.fromEntries(new FormData(f));try{
if(f.dataset.form==='comfort'){
  try{
    await api('rooms/'+f.dataset.id,{comfort:comfortValues(f)});
    $('#dialog').close();
    toast('Soglie di comfort salvate.');
    await poll();
  }catch(err){f.querySelector('.comfort-error').textContent=err.message;}
  return;
}
if(f.dataset.form==='bosch-link'){await beginBoschLink(data.client_id.trim());}else if(f.dataset.form==='standby-schedule'){await api('settings/standby',data);delete f.dataset.dirty;toast('Fascia oraria salvata.');await poll();}else if(f.dataset.form==='assignment'){await api(`devices/${f.dataset.id}/assignment`,data);$('#dialog').close();toast('Nome e stanza salvati.');await poll();}else if(f.dataset.form==='insights'){await api('insights/settings',{enabled:data.enabled==='true',ratio:Number(data.ratio),extra_w:Number(data.extra_w),duration_minutes:Number(data.duration_minutes)});$('#dialog').close();toast('Avvisi salvati.');await poll();}else if(['setpoint','brightness'].includes(f.dataset.form)){const action=f.dataset.form;const ok=await send(f.dataset.id,action,Number(data.target??data.brightness));if(ok)$('#dialog').close();}else{const values={};for(const [k,v]of Object.entries(data))values[k]=k==='panel_name'?v:['audio_enabled','standby_enabled'].includes(k)?v==='true':Number(v);await api('settings',values);delete f.dataset.dirty;toast('Impostazioni salvate.');await poll();}}catch(err){toast(err.message);}finally{button.disabled=false;}});
$('#dialog').addEventListener('close',()=>{
  if($('#dialog #battery-details'))($('[data-action=battery-alert]')||$('#main')).focus({preventScroll:true});
  if((route==='home'||overviewTitles[route])&&$('#dialog #energy-alert-details'))($('#energy-alert-button')||$('#main')).focus({preventScroll:true});
});
$('#dialog').addEventListener('click',e=>{if(e.target===$('#dialog')){const r=$('#dialog').getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('#dialog').close();}});
const hash=location.hash.slice(1);if(hash.startsWith('room/')){route='room';roomId=hash.slice(5);}else if(['scenes','departure','appliances'].includes(hash)||nav.some(n=>n[0]===hash))route=hash;
poll();setInterval(poll,3000);setInterval(()=>{if(!S)return;const clock=$('.clock');if(clock)clock.textContent=new Date().toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'});if(sleeping)renderAmbient();if(S.settings.standby_enabled&&!sleeping&&route!=='settings'&&!$('#dialog').open&&Date.now()-lastInteraction>S.settings.standby_seconds*1000&&S.energy.status!=='alarm')sleep();},1000);
