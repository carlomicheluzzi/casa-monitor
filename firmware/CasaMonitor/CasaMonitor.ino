#include "src/board/lvgl_port/lvgl_port.h"
#include "src/network_ui.h"
#include "src/cloud_service.h"
#include "src/alarm_audio.h"
#include "src/device_ui.h"
#include "src/device_platform.h"
#include "src/local_service.h"
#include "src/update_service.h"
#include "src/version.h"
#include "src/tls_memory.h"

casa::EspWifiPlatform wifi;
casa::WifiModel connection(wifi);
casa::NetworkUi screen;
casa::CloudService cloud;
casa::AlarmAudio audio;
casa::EnergyModel simulation;
casa::DeviceOptions options;
casa::DeviceUi deviceScreen;
casa::LocalService local;
casa::UpdateService updates;
bool demo=false;
int scenario=0;

void setup() {
    Serial.begin(115200);
    Serial.println(casa::FIRMWARE_MARKER);
    Serial.printf("CasaMonitor %s / Waveshare ESP32-S3-Touch-LCD-4.3C\n",casa::FIRMWARE_VERSION);
    // Board initialization follows Waveshare's 12_lvgl_transplant example.
    DEV_I2C_Init();
    IO_EXTENSION_Init();
    Serial.println("I2C e IO expander pronti");
    auto touch=touch_gt911_init(DEV_I2C_Get_Bus_Device());
    Serial.println("Touch GT911 pronto");
    auto display=waveshare_esp32_s3_rgb_lcd_init();
    ESP_ERROR_CHECK(lvgl_port_init(display,touch));
    Serial.println("LCD e LVGL pronti");
    casa::initTlsMemory();
    wifi.init();
    connection.start(millis());
    cloud.begin();
    casa::loadDeviceOptions(options);
    casa::configureDisplay(options);
    local.begin();local.configure(options,cloud.live.config);
    updates.begin(cloud);updates.configure(options);cloud.attachUpdates(options,updates);
    if(lvgl_port_lock(-1)) {
        screen.init();
        deviceScreen.init(screen.settingsPanel());deviceScreen.deferOpen=true;
        screen.update(connection);
        lvgl_port_unlock();
    }
    waveshare_rgb_lcd_bl_on();
    audio.begin();
    Serial.println("Interfaccia pronta; configurazione Wi-Fi disponibile sul display");
}

void loop() {
    // Keep asynchronous results until the display task can accept them.
    static bool pendingScan=false;
    static std::vector<casa::ScanNetwork> found;
    static std::string scanError, pendingError;
    casa::UiRequest command;
    casa::EnergyRequest energyCommand;
    casa::DeviceRequest deviceCommand;
    if(lvgl_port_lock(50)) { command=screen.takeRequest(); energyCommand=screen.energy.takeRequest(); deviceCommand=deviceScreen.takeRequest(); lvgl_port_unlock(); }
    if(command.action==casa::UiAction::Apply) {
        pendingError=connection.apply(command.config,command.keepPassword,millis());
    } else if(command.action==casa::UiAction::Retry) {
        connection.retry(millis());
    } else if(command.action==casa::UiAction::Scan) {
        wifi.scan();
    }
    connection.tick(millis());
    cloud.localStackFree=local.freeStack();cloud.serialInput();
    static uint32_t localRevision=0;
    if(localRevision!=cloud.revision()){localRevision=cloud.revision();local.configure(options,cloud.live.config);}
    static int pendingDevicePage=0;
    std::string deviceResult;
    switch(deviceCommand.action) {
        case casa::DeviceAction::OpenDisplay: pendingDevicePage=1; break;
        case casa::DeviceAction::OpenLocal: pendingDevicePage=2; break;
        case casa::DeviceAction::OpenUpdates: pendingDevicePage=3; break;
        case casa::DeviceAction::OpenAudio: pendingDevicePage=4; break;
        default: break;
    }
    if(pendingDevicePage) cloud.pause(true);
    if(deviceCommand.action==casa::DeviceAction::SaveVolume){
        deviceResult=audio.saveVolume(deviceCommand.volume)?"Volume salvato":"Salvataggio non riuscito";
    }else if(deviceCommand.action==casa::DeviceAction::TestVolume){
        audio.test(deviceCommand.volume);
    }else if(deviceCommand.action==casa::DeviceAction::Save){
        if(casa::saveDeviceOptions(deviceCommand.options)){
            options=deviceCommand.options;casa::configureDisplay(options);local.configure(options,cloud.live.config);updates.configure(options);deviceResult="Impostazioni salvate";
        }else deviceResult="Salvataggio non riuscito";
    }else if(deviceCommand.action==casa::DeviceAction::Discover)local.discover();
    else if(deviceCommand.action==casa::DeviceAction::Check)updates.check();
    else if(deviceCommand.action==casa::DeviceAction::Install)updates.install();
    casa::RawReadings localReadings;std::vector<casa::LocalDeviceView> localDevices;std::vector<casa::MeterSource> localCatalog;
    casa::BoilerHolds boilerHolds;
    local.snapshot(localReadings,localDevices,localCatalog,boilerHolds);cloud.mergeCatalog(localCatalog);
    cloud.tick(millis(),connection.state==casa::Connection::Online,&localReadings,&options);
    static uint32_t lastDemo=0,lastDisplay=0;
    if(energyCommand.action==casa::EnergyAction::ToggleDemo) {demo=!demo;lastDemo=0;}
    local.pauseBoilers(demo||updates.maintenance()||connection.state!=casa::Connection::Online);
    if(energyCommand.action==casa::EnergyAction::Scenario) {scenario=energyCommand.scenario;lastDemo=0;}
    if(energyCommand.action==casa::EnergyAction::Mute) (demo?simulation:cloud.live).mute(millis());
    bool saveFailed=false;
    if(energyCommand.action==casa::EnergyAction::SaveConfig) {
        local.pauseBoilers(true);
        saveFailed=!cloud.saveConfig(energyCommand.config);
        if(!saveFailed) {
            localRevision=cloud.revision();
            local.configure(options,cloud.live.config);
            boilerHolds={};
        }
    }
    if(demo&&(!lastDemo||uint32_t(millis()-lastDemo)>=3000)) {
        simulation.configure(cloud.live.config);simulation.simulate(scenario,millis());lastDemo=millis();
    }
    simulation.tick(millis());
    audio.setAlarm((demo?simulation:cloud.live).audible);
    // A reboot clears the in-memory restore timers. Defer OTA until both
    // boiler holds are over, even if the total has already dropped.
    bool safe=!demo&&cloud.live.complete&&!cloud.live.alarm&&!boilerHolds[0].active&&!boilerHolds[1].active;
    updates.tick(safe,safe&&cloud.live.total<cloud.live.config.warning);
    auto updateView=updates.snapshot();
    local.deferScan(updateView.busy&&updateView.available);
    static int previousState=-1;
    static uint32_t lastDiagnostic=0;
    int state=static_cast<int>(connection.state);
    if(state!=previousState || uint32_t(millis()-lastDiagnostic)>=10000) {
        const char *names[]={"da configurare","collegamento in corso","collegato","non raggiungibile"};
        Serial.printf("Wi-Fi: %s\n",names[state]);
        previousState=state;
        lastDiagnostic=millis();
    }
    if(!pendingScan) {
        scanError.clear();
        pendingScan=wifi.scanFinished(found,scanError);
    }
    if(lvgl_port_lock(50)) {
        screen.update(connection);
        deviceScreen.updateAudio(audio.volume(),audio.available());
        if(screen.networkVisible()){if(deviceScreen.visible())deviceScreen.close();pendingDevicePage=0;}
        if(pendingDevicePage&&!updateView.busy&&cloud.paused()){deviceScreen.update(options,localDevices,updateView);deviceScreen.open(pendingDevicePage);pendingDevicePage=0;}
        const bool returned=screen.returnIfIdle(deviceScreen,demo,updateView.busy||pendingDevicePage!=0);
        if(returned){scenario=0;lastDemo=0;}
        cloud.pause(deviceScreen.visible()||pendingDevicePage!=0);
        if(returned||uint32_t(millis()-lastDisplay)>=500||energyCommand.action!=casa::EnergyAction::None) {
            screen.energy.update(demo?simulation:cloud.live,demo,scenario,audio.available(),cloud.catalog);
            screen.energy.updateBoilers(demo?casa::BoilerHolds{}:boilerHolds,millis());
            deviceScreen.update(options,localDevices,updateView);
            lastDisplay=millis();
        }
        if(energyCommand.action==casa::EnergyAction::SaveConfig) {
            if(saveFailed) screen.energy.error("Salvataggio non riuscito. Riprova.");
            else screen.energy.closeOverlay();
        }
        if(!deviceResult.empty())deviceScreen.result(deviceResult);
        casa::tickDisplay((demo?simulation:cloud.live).alarm,!cloud.live.complete,demo||!screen.homeVisible()||deviceScreen.visible()||pendingDevicePage!=0||updateView.busy,updates.maintenance());
        if(pendingScan) { screen.scanResults(found,scanError); pendingScan=false; }
        if(!pendingError.empty()) { screen.error(pendingError); pendingError.clear(); }
        lvgl_port_unlock();
    }
    delay(20);
}
