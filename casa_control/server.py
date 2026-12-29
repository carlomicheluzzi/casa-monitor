"""Loopback HTTP application for the independent Casa Control project."""
import argparse
import asyncio
import json
import os
import platform
import secrets
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import ClientError, web
from . import VERSION
from .model import Home, ROOT, DEFAULTS, ROOMS, validate_comfort, validate_settings, validate_standby_schedule, write_json
from .adapters import Providers, bounded_json
from .plug_schedule import plug_schedule
from .connectivity import Monitor
from .morning_boilers import MorningBoilers
from .tado_actions import TadoActions, TadoError
from .home_connect import HomeConnectError
from .updater import (FEED_URL, TARGET, verify_manifest, download, version,
                      read_json as update_json, idle_state)

STATIC = Path(__file__).with_name('static')
TOKEN = secrets.token_urlsafe(32)
BRANCH = 'codex/casa-control-10'
HOME = web.AppKey('home', Home)
NETWORK = web.AppKey('network', dict)
MONITOR = web.AppKey('connectivity', Monitor)
PROVIDERS = web.AppKey('providers', Providers)
INFLIGHT = web.AppKey('inflight', dict)
SCENES = web.AppKey('scenes', object)
WEATHER = web.AppKey('weather', object)
INSIGHTS = web.AppKey('insights', object)
MAINTENANCE = web.AppKey('maintenance', object)
FIRMWARE = web.AppKey('firmware', object)
APPLIANCES = web.AppKey('appliances', object)
TADO_ACTIONS = web.AppKey('tado_actions', TadoActions)


def update_status(home):
    value = update_json(home.data/'update-status.json')
    allowed = ('enabled', 'phase', 'message', 'checked_at', 'installed_version',
               'available_version', 'rejected_version')
    return {k: value[k] for k in allowed if k in value}


async def health(request):
    meta = update_json(ROOT/'release.json')
    return web.json_response({'version': VERSION, 'target': TARGET, 'commit': meta.get('commit')})


async def update_readiness(request):
    return web.json_response({'ready': request.app[INFLIGHT]['count'] == 0 and not request.app[FIRMWARE].busy and not request.app[APPLIANCES].busy and not request.app[SCENES].active and not request.app[SCENES].stopping and idle_state(request.app[HOME].snapshot())})


@web.middleware
async def boundary(request, handler):
    host = request.host
    if urlsplit('http://'+host).hostname not in ('localhost', '127.0.0.1', '::1'):
        raise web.HTTPForbidden(text='Accesso consentito solo dal computer locale')
    if request.method not in ('GET', 'HEAD'):
        if request.headers.get('Origin') not in (None, 'http://'+host):
            raise web.HTTPForbidden(text='Origine non consentita')
        if not secrets.compare_digest(request.headers.get('X-Casa-Token', ''), TOKEN):
            raise web.HTTPForbidden(text='Token di sessione mancante')
    try:
        response = await handler(request)
    except (ValueError, KeyError, TypeError) as exc:
        # Validation text is controlled by us; library exceptions never reach here.
        response = web.json_response({'error': str(exc) if isinstance(exc, ValueError) else 'Richiesta non valida'}, status=400)
    response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Referrer-Policy': 'no-referrer', 'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    return response


async def payload(request):
    try:
        return await request.json()
    except Exception:
        raise ValueError('Richiesta JSON non valida') from None


async def state(request):
    home = request.app[HOME]
    result = home.snapshot()
    result.update(token=TOKEN, branch=BRANCH)
    monitor = request.app[MONITOR]
    result['network'] = {**request.app[NETWORK], **monitor.result, 'checking': monitor.request.is_set()}
    result['updates'] = update_status(home)
    result['scenes'] = request.app[SCENES].snapshot()
    result['ambient'] = request.app[WEATHER].snapshot()
    result['tado_actions'] = request.app[TADO_ACTIONS].snapshot()
    request.app[INSIGHTS].observe(result)
    result['insights'] = request.app[INSIGHTS].snapshot(result)
    from .insights import departure
    result['departure'] = departure(result, result['scenes'])
    result['maintenance'] = request.app[MAINTENANCE].snapshot()
    result['firmware'] = request.app[FIRMWARE].snapshot()
    result['appliances'] = request.app[APPLIANCES].snapshot()
    return web.json_response(result)


async def schedule(request):
    home = request.app[HOME]
    device = home.devices.get(request.match_info['did'])
    change = None
    if request.method == 'POST':
        change = await payload(request)
        if not isinstance(change, dict):
            raise ValueError('Programmazione non valida')
        if update_json(home.data/'update-maintenance.json').get('until', 0) > time.time():
            return web.json_response({'error': 'Manutenzione in corso. Riprova tra poco.'}, status=503)
    request.app[INFLIGHT]['count'] += 1
    try:
        return web.json_response(await plug_schedule(request.app[PROVIDERS], device, change))
    except (ClientError, OSError):
        return web.json_response({'error': 'Presa non raggiungibile. Rileggi gli orari tra poco.'}, status=502)
    finally:
        request.app[INFLIGHT]['count'] -= 1


async def command(request):
    home = request.app[HOME]
    if update_json(home.data/'update-maintenance.json').get('until', 0) > time.time():
        return web.json_response({'error': 'Manutenzione in corso. Riprova tra poco.'}, status=503)
    value = await payload(request)
    if update_json(home.data/'update-maintenance.json').get('until', 0) > time.time():
        return web.json_response({'error':'Manutenzione in corso. Riprova tra poco.'},status=503)
    if (request.app[SCENES].active or request.app[SCENES].stopping) and value != {'action':'shutter','value':'stop'}:
        return web.json_response({'error':'Scenario in corso: attendi oppure ferma le tapparelle.'},status=409)
    device = home.validate_command(request.match_info['did'], value)
    if device['brand'] == 'Tado' and request.app[TADO_ACTIONS].lock.locked():
        return web.json_response({'error': 'Attendi il completamento dell’operazione Tado in corso.'}, status=409)
    request.app[INFLIGHT]['count'] += 1
    try:
        await request.app[PROVIDERS].command(device, value)
    except Exception:
        # A write is never retried automatically: timeout can mean applied but unconfirmed.
        home.log(device['name'], value['action'], False)
        return web.json_response({'error': 'Comando non confermato. Controlla lo stato del dispositivo prima di riprovare.'}, status=502)
    finally:
        request.app[INFLIGHT]['count'] -= 1
    home.log(device['name'], value['action'], True)
    return web.json_response({'ok': True, 'message': 'Stato confermato dal dispositivo'})


async def tado_action(request):
    value = await payload(request)
    action = request.match_info['action']
    if value != {} or action not in ('link', 'verify', 'boost', 'resume'):
        raise ValueError('Funzione rapida Tado non valida')
    app = request.app
    if (app[INFLIGHT]['count'] or app[SCENES].active or app[SCENES].stopping or app[FIRMWARE].busy
            or update_json(app[HOME].data/'update-maintenance.json').get('until', 0) > time.time()):
        return web.json_response({'error': 'Attendi il completamento delle operazioni in corso.'}, status=409)
    app[INFLIGHT]['count'] += 1
    try:
        actions = app[TADO_ACTIONS]
        if action == 'link':
            result = await actions.begin_link()
        elif action == 'verify':
            result = await actions.finish_link()
        else:
            result = await actions.command(action)
        return web.json_response(result)
    except TadoError as exc:
        return web.json_response({'error': str(exc)}, status=exc.status)
    finally:
        app[INFLIGHT]['count'] -= 1


async def settings(request):
    home = request.app[HOME]
    value = await payload(request)
    if not isinstance(value, dict): raise ValueError('Impostazioni non valide')
    updated = validate_settings(dict(home.settings, **value))
    write_json(home.data/'settings.json', updated)
    home.settings = updated
    return web.json_response({'ok': True})


async def standby_schedule(request):
    home = request.app[HOME]
    schedule = validate_standby_schedule(await payload(request))
    write_json(home.standby_schedule_path, schedule)
    home.standby_schedule = schedule
    return web.json_response({'ok': True})


async def assignment(request):
    home = request.app[HOME]
    home.assign(request.match_info['did'], await payload(request))
    return web.json_response({'ok': True})


async def room_settings(request):
    home = request.app[HOME]
    rid = request.match_info['rid']
    value = await payload(request)
    if rid not in {r[0] for r in ROOMS} or not isinstance(value, dict):
        raise ValueError('Stanza non valida')
    if set(value) == {'comfort'}:
        validate_comfort(value['comfort'])
    elif set(value) != {'zone'} or value['zone'] not in (None, 1, 2) or isinstance(value['zone'], bool):
        raise ValueError('Zona non valida')
    updated = {**home.room_overrides, rid: {**home.room_overrides.get(rid, {}), **value}}
    write_json(home.data/'rooms.json', updated)
    home.room_overrides = updated
    return web.json_response({'ok': True})


async def refresh_network(app):
    from .lan import network
    previous = dict(app[NETWORK])
    try:
        info = await asyncio.to_thread(network)
        current = dict(status='online', ipv4=info['ipv4'], interface=info['interface'], gateway=info['gateway'],
                       hostname=socket.gethostname(), platform=platform.system(), checked_at=time.time())
    except Exception:
        current = dict(status='offline', message='Nessuna rete locale disponibile',
                       hostname=socket.gethostname(), platform=platform.system(), checked_at=time.time())
    app[NETWORK].clear()
    app[NETWORK].update(current)
    def signature(value):
        return value.get('status'), value.get('ipv4'), value.get('interface'), value.get('gateway')
    changed = signature(previous) != signature(current)
    if previous.get('status') != 'waiting' and changed:
        providers = app.get(PROVIDERS)
        if providers:
            await providers.network_changed()
    return changed


async def check_network(request):
    monitor = request.app[MONITOR]
    monitor.request.set()
    return web.json_response({'ok': True}, status=202)


async def network_tick(app):
    monitor = app[MONITOR]
    changed = await refresh_network(app)
    network = app[NETWORK]
    if changed:
        monitor.result = {'internet': 'offline' if network['status']=='offline' else 'waiting'}
    if (not app[INFLIGHT]['count'] and not app[SCENES].active and not app[SCENES].stopping
            and not app[FIRMWARE].busy and not app[PROVIDERS].shutters.timers
            and monitor.needs_reset(app[HOME], network, changed)):
        await app[PROVIDERS].network_changed()
    manual = monitor.request.is_set()
    recovered = await monitor.probe(network, manual, changed)
    if recovered or ((changed or manual) and monitor.result.get('internet') == 'online'):
        if app[WEATHER].failed:
            app[WEATHER].retry.set()
        if app[APPLIANCES].status in ('offline', 'partial'):
            app[APPLIANCES].retry.set()
    if manual:
        monitor.request.clear()


async def network_task(app):
    monitor = app[MONITOR]
    while True:
        try:
            await asyncio.wait_for(network_tick(app), 40)
        except Exception:
            # A failed system probe or transport cleanup must not stop future attempts.
            monitor.result = dict(internet='error', tested_at=time.time())
            monitor.request.clear()
            monitor.next_check = 0
        try:
            await asyncio.wait_for(monitor.request.wait(), 15)
        except asyncio.TimeoutError:
            pass


async def network_settings(request):
    if platform.system() == 'Darwin':
        args = ['/usr/bin/open', 'x-apple.systempreferences:com.apple.Network-Settings.extension']
    elif platform.system() == 'Linux':
        args = ['/usr/bin/systemctl', '--user', 'start', 'casa-control-network.service']
    else:
        raise ValueError('Apri le impostazioni di rete del sistema operativo')
    process = await asyncio.create_subprocess_exec(*args,
                                                  stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    if await process.wait():
        raise ValueError('Impossibile aprire le impostazioni di rete sul display')
    return web.json_response({'ok': True, 'message': 'Impostazioni di rete aperte sul display'})


async def update_check(request):
    try:
        raw = await asyncio.to_thread(download, FEED_URL, 32768)
        manifest = verify_manifest(raw, (ROOT/'casa_control/update-public-key.pem').read_bytes())
        newer = version(manifest['version']) > version(VERSION)
        configured = update_status(request.app[HOME]).get('enabled') is True
        message = ('Release firmata disponibile. Verrà preparata al prossimo controllo automatico.' if configured else
                   'Release firmata disponibile. Attiva prima il servizio aggiornamenti sul Raspberry.') if newer else 'Casa Control è aggiornato.'
        return web.json_response({'checked_at': time.time(), 'version': VERSION,
            'release': {'tag': 'casa-control-v'+manifest['version'],
                        'url': f"https://github.com/carlomicheluzzi/casa-monitor/releases/tag/casa-control-v{manifest['version']}"},
            'message': message})
    except Exception:
        return web.json_response({'error': 'Canale aggiornamenti non raggiungibile o firma non valida. Il pannello continua a funzionare.'}, status=502)


def history_selection(request):
    if set(request.query)-{'year','compare','zone','month'}:
        raise ValueError('Filtro storico non valido')
    from .energy_history import ROME
    from datetime import datetime
    return dict(year=request.query.get('year',str(datetime.now(ROME).year)),
                compare=request.query.get('compare'),zone=request.query.get('zone','all'),month=request.query.get('month'))


async def energy_history(request):
    return web.json_response(request.app[HOME].energy_history.report(**history_selection(request)))


async def energy_csv(request):
    body = request.app[HOME].energy_history.export_csv(**history_selection(request))
    return web.Response(text=body,content_type='text/csv',charset='utf-8',
                        headers={'Content-Disposition':'attachment; filename="casa-control-consumi.csv"'})


async def scene_preview(request):
    value = await payload(request)
    if (not isinstance(value,dict) or set(value)-{'scene','groups','device_id'} or 'scene' not in value
            or 'device_id' in value and not isinstance(value['device_id'],str)):
        raise ValueError('Scenario non valido')
    return web.json_response(request.app[SCENES].preview(value['scene'],value.get('groups'),value.get('device_id')))


async def scene_start(request):
    value = await payload(request)
    if update_json(request.app[HOME].data/'update-maintenance.json').get('until',0) > time.time() or request.app[INFLIGHT]['count']:
        raise ValueError('Attendi il completamento delle operazioni in corso')
    if not isinstance(value,dict) or set(value)!={'token'} or not isinstance(value['token'],str):
        raise ValueError('Conferma scenario non valida')
    job = request.app[SCENES].start(value['token'])
    return web.json_response({'job_id':job},status=202)


async def scene_stop(request):
    results = await request.app[SCENES].stop_shutters()
    return web.json_response({'results':results,'ok':bool(results) and all(r['confirmed'] for r in results)})


async def insights_settings(request):
    value = await payload(request)
    if not isinstance(value, dict): raise ValueError('Impostazioni avvisi non valide')
    request.app[INSIGHTS].configure(value)
    return web.json_response({'ok':True})


async def backup_start(request):
    if platform.system()!='Linux' or not request.app[MAINTENANCE].snapshot()['backup'].get('enabled'):
        raise ValueError('Backup automatico da configurare su Casa Control')
    write_json(request.app[HOME].data/'backup-request.json',{'at':time.time()})
    proc=await asyncio.create_subprocess_exec('/usr/bin/systemctl','--user','start','--no-block','casa-control-backup.service',stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
    if await proc.wait():raise ValueError('Impossibile avviare il backup')
    return web.json_response({'ok':True,'message':'Backup richiesto. Attende tapparelle ferme e comandi completati.'})


async def firmware_audit(request):
    value=await payload(request)
    if value!={}:raise ValueError('Richiesta audit non valida')
    if not request.app[FIRMWARE].providers:raise ValueError('Collegamenti firmware non disponibili')
    request.app[FIRMWARE].audit()
    return web.json_response({'ok':True},status=202)

async def appliances_refresh(request):
    if await payload(request) != {}:
        raise ValueError('Richiesta elettrodomestici non valida')
    await request.app[APPLIANCES].refresh()
    return web.json_response(request.app[APPLIANCES].snapshot())


async def home_connect_link(request):
    action = request.match_info['action']
    value = await payload(request)
    if not isinstance(value, dict) or (
        action == 'begin' and set(value) - {'client_id'} or action == 'verify' and value
    ) or action not in ('begin','verify'):
        raise ValueError('Richiesta Home Connect non valida')
    app = request.app
    if update_json(app[HOME].data/'update-maintenance.json').get('until', 0) > time.time():
        return web.json_response({'error':'Aggiornamento in corso. Riprova tra poco.'}, status=409)
    app[INFLIGHT]['count'] += 1
    try:
        connect = app[APPLIANCES].bosch
        result = await connect.begin(value.get('client_id')) if action == 'begin' else await connect.finish()
        return web.json_response(result)
    except HomeConnectError as exc:
        return web.json_response({'error':str(exc)}, status=409)
    finally:
        app[INFLIGHT]['count'] -= 1


async def firmware_preview(request):
    value=await payload(request)
    if not isinstance(value,dict) or set(value)!={'key'} or not isinstance(value['key'],str):raise ValueError('Dispositivo firmware non valido')
    return web.json_response(await request.app[FIRMWARE].preview(value['key']))


async def firmware_start(request):
    value=await payload(request)
    if not isinstance(value,dict) or set(value)!={'token'} or not isinstance(value['token'],str):raise ValueError('Conferma firmware non valida')
    if request.app[INFLIGHT]['count'] or request.app[SCENES].active or request.app[SCENES].stopping or update_json(request.app[HOME].data/'update-maintenance.json').get('until',0)>time.time():raise ValueError('Attendi il completamento delle operazioni in corso')
    request.app[FIRMWARE].start_update(value['token'])
    return web.json_response({'ok':True},status=202)


async def serve(request):
    name = request.match_info.get('file', 'index.html')
    if name not in ('index.html', 'app.js', 'style.css', 'manifest.webmanifest'):
        raise web.HTTPNotFound()
    return web.FileResponse(STATIC/name)


def create_app(home=None, live=True):
    app = web.Application(middlewares=[boundary], client_max_size=8192)
    app[HOME] = home or Home()
    app[NETWORK] = {'status': 'waiting', 'platform': platform.system()}
    app[MONITOR] = Monitor(app[HOME].data)
    app[INFLIGHT] = {'count': 0}
    app[TADO_ACTIONS] = TadoActions(app[HOME])
    from .scenes import Scenes
    app[SCENES] = Scenes(app[HOME],None)
    from .weather import Weather
    app[WEATHER] = Weather(app[HOME].data)
    from .insights import Insights
    from .maintenance import Maintenance
    app[INSIGHTS] = Insights(app[HOME])
    app[MAINTENANCE] = Maintenance(app[HOME])
    from .firmware import Firmware
    from .appliance_monitor import ApplianceMonitor
    app[APPLIANCES] = ApplianceMonitor(app[HOME].data)
    app[FIRMWARE] = Firmware(app[HOME], appliances=app[APPLIANCES])
    app.add_routes([web.get('/', serve), web.get('/assets/{file}', serve), web.get('/api/state', state),
                    web.get('/api/devices/{did}/schedule', schedule), web.post('/api/devices/{did}/schedule', schedule),
                    web.post('/api/devices/{did}/command', command), web.post('/api/devices/{did}/assignment', assignment),
                    web.post('/api/settings', settings), web.post('/api/settings/standby', standby_schedule),
                    web.post('/api/rooms/{rid}', room_settings),
                    web.post('/api/tado/actions/{action}', tado_action),
                    web.post('/api/network/open', network_settings), web.post('/api/network/check', check_network),
                    web.post('/api/updates/check', update_check),
                    web.get('/api/health', health), web.get('/api/update-readiness', update_readiness)])
    app.add_routes([web.get('/api/energy/history',energy_history),web.get('/api/energy/export.csv',energy_csv),
                    web.post('/api/scenes/preview',scene_preview),web.post('/api/scenes/start',scene_start),
                    web.post('/api/scenes/stop',scene_stop),
                    web.post('/api/insights/settings',insights_settings),
                    web.post('/api/maintenance/backup',backup_start),web.post('/api/appliances/refresh',appliances_refresh),
                    web.post('/api/appliances/bosch/link/{action}',home_connect_link),
                    web.post('/api/firmware/audit',firmware_audit),web.post('/api/firmware/preview',firmware_preview),web.post('/api/firmware/start',firmware_start)])
    async def context(app):
        if live:
            await app[WEATHER].start()
            providers = Providers(app[HOME])
            app[PROVIDERS] = providers
            app[FIRMWARE].providers = providers
            app[SCENES].providers = providers
            await providers.start()
            task = asyncio.create_task(network_task(app))
            maintenance_task = asyncio.create_task(app[MAINTENANCE].run())
            appliance_task = asyncio.create_task(app[APPLIANCES].run())
            async def observations():
                while True:
                    app[INSIGHTS].observe(app[HOME].snapshot())
                    await asyncio.sleep(15)
            observations_task = asyncio.create_task(observations())
            morning_task = None
            if os.environ.get('CASA_UPDATE_SHARE'):
                def occupied():
                    return (app[SCENES].active or app[SCENES].stopping or app[FIRMWARE].busy
                            or update_json(app[HOME].data/'update-maintenance.json').get('until', 0) > time.time())
                morning_task = asyncio.create_task(MorningBoilers(app[HOME], providers).run(occupied, app[INFLIGHT]))
        yield
        await app[FIRMWARE].close()
        await app[SCENES].close()
        await app[WEATHER].close()
        if live:
            task.cancel(); maintenance_task.cancel(); observations_task.cancel(); appliance_task.cancel()
            if morning_task:
                morning_task.cancel()
                await asyncio.gather(morning_task, return_exceptions=True)
            await asyncio.gather(task, maintenance_task, observations_task, appliance_task, return_exceptions=True)
            await providers.close()
        app[HOME].history.close()
    app.cleanup_ctx.append(context)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8780)
    args = parser.parse_args()
    web.run_app(create_app(), host='127.0.0.1', port=args.port, access_log=None, print=lambda message: print(f'Casa Control {VERSION} · http://127.0.0.1:{args.port}', flush=True))


if __name__ == '__main__': main()
