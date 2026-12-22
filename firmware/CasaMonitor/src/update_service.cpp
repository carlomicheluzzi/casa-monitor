#include "update_service.h"
#include "ota_transfer.h"
#include <memory>
#include <esp_heap_caps.h>
#include "crypto_util.h"
#include "update_key.h"
#include "version.h"
#include <WiFi.h>
#include <HTTPClient.h>
#include <NetworkClientSecure.h>
#include <esp_ota_ops.h>
#include <mbedtls/sha256.h>
#include <ctime>
#include <Preferences.h>
extern const uint8_t rootBundleStart[] asm("_binary_x509_crt_bundle_start");
extern const uint8_t rootBundleEnd[] asm("_binary_x509_crt_bundle_end");
extern "C" uint32_t casa_lvgl_heartbeat();
// Arduino otherwise marks a pending image valid before setup() can test it.
// This overrides a weak C symbol in esp32-hal-misc.c. Without C linkage
// the core selects its default and confirms OTA before setup().
extern "C" bool verifyRollbackLater(){return true;}
namespace casa {
namespace {
class Body:public Stream {public:std::string text;uint32_t at=millis();
    size_t write(uint8_t b)override{return write(&b,1);}size_t write(const uint8_t *p,size_t n)override{if(text.size()+n>12000||uint32_t(millis()-at)>20000)return 0;text.append(reinterpret_cast<const char *>(p),n);return n;}
    int available()override{return 0;}int read()override{return -1;}int peek()override{return -1;}void flush()override{}
};
bool open(HTTPClient &http,NetworkClientSecure &client,std::string url,int *httpCode=nullptr,int *tlsError=nullptr,unsigned *redirects=nullptr){
    http.setTimeout(5000);http.setConnectTimeout(5000);http.setReuse(false);http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
    for(unsigned hop=0;hop<4;++hop){if(!httpsUrlAllowed(url,4096))return false;const char *headers[]={"Location"};http.collectHeaders(headers,1);
        if(!http.begin(client,url.c_str()))return false;int code=http.GET();if(httpCode)*httpCode=code;if(tlsError){char reason[128];*tlsError=code<0?client.lastError(reason,sizeof(reason)):0;}
        if(code==200)return true;
        if(code==301||code==302||code==303||code==307||code==308){url=http.header("Location").c_str();if(redirects)*redirects=hop+1;http.end();client.stop();continue;}
        http.end();client.stop();return false;
    }return false;
}
bool pendingCode(unsigned code){Preferences p;if(!p.begin("casa-device",false))return false;bool ok=p.putUInt("pending_code",code)==sizeof(uint32_t);p.end();return ok;}
void setupTls(NetworkClientSecure &client){client.setCACertBundle(rootBundleStart,size_t(rootBundleEnd-rootBundleStart));client.setHandshakeTimeout(10);}
}
void UpdateService::begin(CloudService &c){cloud=&c;mutex=xSemaphoreCreateMutex();bootAt=millis();esp_ota_img_states_t state;
    pendingBoot=esp_ota_get_state_partition(esp_ota_get_running_partition(),&state)==ESP_OK&&state==ESP_OTA_IMG_PENDING_VERIFY;
    Preferences metadata;if(metadata.begin("casa-device",false)){
        auto pending=metadata.getUInt("pending_code",0);blockedCode=metadata.getUInt("blocked_code",0);
        if(pending&&pending!=FIRMWARE_CODE){esp_ota_img_states_t previous;auto *other=esp_ota_get_next_update_partition(nullptr);
            if(other&&esp_ota_get_state_partition(other,&previous)==ESP_OK&&(previous==ESP_OTA_IMG_INVALID||previous==ESP_OTA_IMG_ABORTED)){blockedCode=pending;metadata.putUInt("blocked_code",pending);}
            metadata.putUInt("pending_code",0);
        }metadata.end();
    }
    bootReady.store(!pendingBoot);if(pendingBoot)enableLoopWDT();
    // OTA runs on the existing cloud worker after it releases its TLS socket.
    // No additional permanent task stack and no simultaneous TLS handshakes.
}
void UpdateService::configure(const DeviceOptions &v){xSemaphoreTake(mutex,portMAX_DELAY);bool changed=options.manifestUrl!=v.manifestUrl;options=v;++generation;if(changed){release={};view.available=false;view.progress=0;view.version.clear();view.notes.clear();view.signatureVerified=false;view.manifestCompatible=false;view.httpCode=0;view.tlsError=0;view.redirects=0;view.checkedAt=0;attempted=false;}if(!view.busy)view.status=v.manifestUrl.empty()?"Indirizzo del repository da configurare":"Pronto per verificare gli aggiornamenti";xSemaphoreGive(mutex);}
UpdateView UpdateService::snapshot(){xSemaphoreTake(mutex,portMAX_DELAY);auto v=view;v.maintenance=dark.load();v.bootVerified=bootReady.load();xSemaphoreGive(mutex);return v;}
void UpdateService::status(const std::string &s,bool busy){xSemaphoreTake(mutex,portMAX_DELAY);view.status=s;view.busy=busy;xSemaphoreGive(mutex);}
void UpdateService::tick(bool safe,bool quiet){safeNow.store(safe);
    auto now=millis();if(quiet&&!wasQuiet)quietAt=now;wasQuiet=quiet;
    DeviceOptions cfg;UpdateView current;xSemaphoreTake(mutex,portMAX_DELAY);cfg=options;current=view;xSemaphoreGive(mutex);
    bool manual=checkRequested.exchange(false),install=installRequested.exchange(false);
    bool due=cfg.dailyCheck&&(!attempted||uint32_t(now-lastCheck)>=retry.load());
    bool automatic=cfg.autoInstall&&quiet&&uint32_t(now-quietAt)>=300000&&(!installAttempted||uint32_t(now-lastInstall)>=3600000);
    bool doInstall=current.available&&(install||automatic);
    if(!current.busy&&(manual||due||doInstall)){
        if(cfg.manifestUrl.empty()){if(manual||install)status("Configura prima l’indirizzo HTTPS del repository");}
        else if(WiFi.status()!=WL_CONNECTED){if(manual||install)status("Wi-Fi non collegato");}
        else if(doInstall&&(!safe||!bootReady.load())){if(install)status("Attendi fine avvio, letture valide e nessun allarme o boiler in attesa");}
        else {scheduledInstall.store(doInstall);status(doInstall?"Preparazione aggiornamento…":"Verifica aggiornamenti…",true);
            if(cloud->schedule(entry,this)){attempted=true;lastCheck=now;if(doInstall){wasQuiet=false;lastInstall=now;installAttempted=true;}}
            else {attempted=true;lastCheck=now;retry.store(60000);status("Connessione occupata: riprova tra poco");}
        }
    }
    if(pendingBoot){auto beat=casa_lvgl_heartbeat();now=millis();if(uint32_t(now-bootAt)>10000&&(!beat||uint32_t(now-beat)>5000))esp_ota_mark_app_invalid_rollback_and_reboot();
        if(uint32_t(now-bootAt)>=60000&&beat&&uint32_t(now-beat)<2000){if(esp_ota_mark_app_valid_cancel_rollback()==ESP_OK){pendingBoot=false;bootReady.store(true);disableLoopWDT();pendingCode(0);Serial.println("OTA: avvio validato");}}
    }
}
void UpdateService::entry(void *self){static_cast<UpdateService *>(self)->task();}
bool UpdateService::fetch(const std::string &url,std::string &body){NetworkClientSecure client;setupTls(client);HTTPClient http;bool ok=false;
    int code=0,tls=0;unsigned redirects=0;
    if(open(http,client,url,&code,&tls,&redirects)&&http.getSize()<=12000){Body response;ok=http.writeToStream(&response)>0;if(ok)body=std::move(response.text);}
    http.end();client.stop();xSemaphoreTake(mutex,portMAX_DELAY);view.httpCode=code;view.tlsError=tls;view.redirects=redirects;xSemaphoreGive(mutex);return ok;
}
bool UpdateService::apply(const ReleaseInfo &v){
    auto fail=[&](const std::string &reason){
        dark.store(false);
        status(reason+" · versione attuale conservata");
        return false;
    };
    const char *unsafe="Installazione sospesa · controlla consumi, dati e boiler";
    if(!safeNow.load()||!bootReady.load())return fail(unsafe);
    const auto *slot=esp_ota_get_next_update_partition(nullptr);
    if(!slot||!v.size||v.size>slot->size)return fail("Spazio OTA insufficiente");

    // Stage the signed release in external RAM before erasing a single sector.
    // No flash operations compete with TLS or the download's receive window.
    using Buffer=std::unique_ptr<uint8_t,decltype(&heap_caps_free)>;
    Buffer image(static_cast<uint8_t *>(heap_caps_malloc(v.size,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT)),heap_caps_free);
    if(!image)return fail("Memoria esterna insufficiente");
    status("Connessione al server del firmware…",true);
    int code=0,tls=0;
    unsigned redirects=0;
    auto record=[&](unsigned percent){
        xSemaphoreTake(mutex,portMAX_DELAY);
        view.httpCode=code;view.tlsError=tls;view.redirects=redirects;view.progress=percent;
        xSemaphoreGive(mutex);
    };
    record(0);
    {
        NetworkClientSecure client;setupTls(client);HTTPClient http;
        const bool opened=open(http,client,v.url,&code,&tls,&redirects);
        record(0);
        if(!opened){
            http.end();client.stop();
            return fail(tls?"Connessione TLS fallita ("+std::to_string(tls)+")":"Download non disponibile (HTTP "+std::to_string(code)+")");
        }
        // GitHub release assets use Content-Length. Require an exact size so
        // raw chunk framing can never be mistaken for firmware bytes.
        if(http.getSize()!=int(v.size)){
            http.end();client.stop();return fail("Dimensione del download assente o errata");
        }
        status("Scarico "+v.version+" · 0%",true);
        unsigned previous=0;
        const auto result=downloadImage(client,image.get(),v.size,[]{return millis();},
            [&]{return safeNow.load();},[&](size_t n){
                const unsigned percent=unsigned(n*100/v.size);
                if(percent==previous)return;
                previous=percent;record(percent);
                status("Scarico "+v.version+" · "+std::to_string(percent)+"%",true);
            },[]{vTaskDelay(pdMS_TO_TICKS(5));});
        http.end();client.stop();
        if(result==TransferResult::Unsafe)return fail(unsafe);
        if(result==TransferResult::TimedOut)return fail("Tempo di download scaduto");
        if(result!=TransferResult::Complete)return fail("Download interrotto al "+std::to_string(previous)+"%");
    }
    status("Verifica del firmware…",true);
    unsigned char digest[32];
    if(mbedtls_sha256(image.get(),v.size,digest,0)!=0)return fail("Verifica SHA-256 non riuscita");
    const char *hex="0123456789abcdef";
    std::string actual;actual.reserve(64);
    for(auto b:digest){actual+=hex[b>>4];actual+=hex[b&15];}
    if(actual!=v.sha256)return fail("Firmware non integro");
    if(!safeNow.load())return fail(unsafe);

    status("Firmware verificato. Schermo spento durante la scrittura, poi riavvio…",true);
    vTaskDelay(pdMS_TO_TICKS(1400));
    dark.store(true);vTaskDelay(pdMS_TO_TICKS(150));
    if(!safeNow.load())return fail(unsafe);
    // Keep the flash driver's source in internal RAM while cache is disabled.
    constexpr size_t block=4096;
    Buffer page(static_cast<uint8_t *>(heap_caps_malloc(block,MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),heap_caps_free);
    if(!page)return fail("Memoria interna insufficiente per installare");
    esp_ota_handle_t handle;
    auto err=esp_ota_begin(slot,OTA_WITH_SEQUENTIAL_WRITES,&handle);
    if(err!=ESP_OK)return fail(std::string("Preparazione flash fallita · ")+esp_err_to_name(err));
    for(size_t offset=0;offset<v.size;offset+=block){
        if(!safeNow.load()){esp_ota_abort(handle);return fail(unsafe);}
        const size_t n=std::min(block,v.size-offset);
        memcpy(page.get(),image.get()+offset,n);
        err=esp_ota_write(handle,page.get(),n);
        if(err!=ESP_OK){esp_ota_abort(handle);return fail(std::string("Scrittura fallita · ")+esp_err_to_name(err));}
        if(offset%(16*block)==0)vTaskDelay(1);
    }
    image.reset();page.reset();
    err=esp_ota_end(handle);
    if(err!=ESP_OK)return fail(std::string("Controllo flash fallito · ")+esp_err_to_name(err));
    if(!safeNow.load())return fail(unsafe);
    if(!pendingCode(v.code))return fail("Salvataggio versione non riuscito");
    if(!safeNow.load()){pendingCode(0);return fail(unsafe);}
    err=esp_ota_set_boot_partition(slot);
    if(err!=ESP_OK){pendingCode(0);return fail(std::string("Avvio non impostato · ")+esp_err_to_name(err));}
    status("Aggiornamento verificato. Riavvio…",true);
    vTaskDelay(pdMS_TO_TICKS(200));ESP.restart();
    return true;
}
void UpdateService::task(){
    DeviceOptions cfg;uint32_t gen;ReleaseInfo candidate;
    xSemaphoreTake(mutex,portMAX_DELAY);cfg=options;gen=generation;candidate=release;xSemaphoreGive(mutex);
    bool success=false,install=scheduledInstall.load();
    if(!install){xSemaphoreTake(mutex,portMAX_DELAY);release={};view.available=false;view.progress=0;view.version.clear();view.notes.clear();view.signatureVerified=false;view.manifestCompatible=false;view.httpCode=0;view.tlsError=0;view.redirects=0;++view.checks;view.checkedAt=millis();xSemaphoreGive(mutex);}
    configTime(0,0,"pool.ntp.org","time.cloudflare.com");auto waitAt=millis();
    while(time(nullptr)<1735689600&&uint32_t(millis()-waitAt)<10000)vTaskDelay(pdMS_TO_TICKS(100));
    if(time(nullptr)<1735689600)status("Ora non sincronizzata: riprova con Internet disponibile");
    else if(install){apply(candidate);}
    else {std::string envelope,payload,error;ReleaseInfo next;auto *slot=esp_ota_get_next_update_partition(nullptr);
        if(!fetch(cfg.manifestUrl,envelope))status("Repository non raggiungibile o risposta troppo grande");
        else if(!verifySignedPayload(envelope,UPDATE_PUBLIC_KEY,payload))status("Firma aggiornamento non valida: pacchetto rifiutato");
        else {
            xSemaphoreTake(mutex,portMAX_DELAY);view.signatureVerified=true;xSemaphoreGive(mutex);
            if(!slot)status("Partizione OTA non disponibile");
            else if(!parseRelease(payload.c_str(),0,slot->size,next,error))status("Manifest firmato ma non compatibile con questo dispositivo");
            else {
                xSemaphoreTake(mutex,portMAX_DELAY);view.manifestCompatible=true;view.version=next.version;view.notes=next.notes;xSemaphoreGive(mutex);
                if(next.code==blockedCode){status("Questa versione ha già fallito l’avvio. Attendo una nuova release");retry.store(86400000);return;}
                if(next.code<=FIRMWARE_CODE){status(std::string("Software aggiornato · installata ")+FIRMWARE_VERSION+" · GitHub "+next.version);success=true;}
                else {xSemaphoreTake(mutex,portMAX_DELAY);if(gen==generation){release=next;view.available=true;view.status="Aggiornamento disponibile: "+next.version;}view.busy=false;xSemaphoreGive(mutex);success=true;}
            }
        }
    }
    retry.store(success?86400000:3600000);
}
}
