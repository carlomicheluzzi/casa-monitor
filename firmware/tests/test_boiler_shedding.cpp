#include "boiler_shedding.h"
#include <cassert>

using namespace casa;

struct TestHome {
    EnergyConfig config;
    BoilerShedding controller;
    RawReadings meters{};
    std::array<BoilerRelay,2> relays{{{true,true,{}},{true,true,{}}}};

    TestHome() {
        config.mappingConfirmed=true;
        config.boilerShedding=true;
        config.boilerWatts={1750,1500};
        config.sources[4]={"Boiler Carlo","aabbccddeeff","switch:0",0};
        config.sources[5]={"Boiler Gloria","aabbccddee00","switch:0",1};
        config.sources[6]={"Lavatrice + asciugatrice","aabbccddee11","switch:0",1};
    }

    BoilerAction sample(uint32_t now,double total,double first=1500,double second=1400,bool paused=false) {
        for(auto &meter:meters) {
            meter.local=meter.online=meter.valid=true;
            meter.receivedAt=now;meter.maxAgeMs=5000;
        }
        for(size_t i=0;i<4;++i)meters[i].power=total/4;
        meters[4].power=first;meters[5].power=second;meters[6].power=2900;
        return controller.evaluate(config,meters,relays,now,paused);
    }

    void drop(uint32_t start) {
        assert(sample(start,5200).index==-1);
        auto action=sample(start+3000,5200);
        assert(action.index==0&&!action.on);
        controller.begin(action,start+3000);
        assert(!controller.holds()[0].active);
        controller.confirmOff(action,config,"test-off",start+3500);
        relays[0]={true,false,"test-off"};
    }
};

int main() {
    TestHome h;
    auto encoded=encodeEnergyConfig(h.config);
    EnergyConfig decoded;
    assert(parseEnergyConfig(encoded.c_str(),decoded));
    assert(decoded.boilerShedding&&decoded.boilerWatts==h.config.boilerWatts);
    decoded.sources[4].source="em1:0";
    assert(!validateEnergyConfig(decoded).empty());
    decoded=h.config;decoded.mappingConfirmed=false;
    assert(!validateEnergyConfig(decoded).empty());

    h.drop(1000);
    const uint32_t due=4500+BoilerHold::minimumOffMs;
    assert(h.controller.holds()[0].remainingMs(4500)==BoilerHold::minimumOffMs);
    assert(!h.controller.holds()[1].active);
    assert(h.sample(due-12000,2200,0).index==-1);
    assert(h.sample(due-1,2200,0).index==-1);
    assert(h.controller.holds()[0].remainingMs(due-1)==1);
    assert(h.sample(due,2600,0).index==-1); // Present load is normal, projected load exceeds 4300 W.
    assert(h.controller.holds()[0].active&&h.controller.holds()[0].remainingMs(due)==0);
    assert(h.sample(due+1000,2200,0).index==-1);
    assert(h.sample(due+11000,2200,0,0,true).index==-1);
    assert(h.sample(due+12000,2200,0).index==-1);
    auto restore=h.sample(due+22000,2200,0);
    assert(restore.index==0&&restore.on);
    h.controller.begin(restore,due+22000);
    assert(!h.controller.holds()[0].active);
    assert(h.sample(due+37000,2200,0).index==-1); // Ambiguous ON response is not retried.

    TestHome manual;manual.drop(1000);
    manual.relays[0].tag="another-controller";
    assert(manual.sample(due+5000,1000,0).index==-1);
    assert(!manual.controller.holds()[0].active);
    assert(manual.sample(due+16000,1000,0).index==-1);
    TestHome reboot;
    reboot.relays[0]={true,false,"test-off"};
    assert(reboot.sample(due+16000,1000,0).index==-1);

    TestHome safeguards;
    safeguards.config.boilerShedding=false;
    assert(safeguards.sample(1000,7000).index==-1);
    assert(safeguards.sample(8000,7000).index==-1);
    safeguards.config.boilerShedding=true;
    assert(safeguards.sample(9000,7000,0,0).index==-1);
    assert(safeguards.sample(12500,7000,0,0).index==-1); // Laundry is not a candidate.
    safeguards.meters[0].local=false;
    assert(safeguards.controller.evaluate(safeguards.config,safeguards.meters,safeguards.relays,13000,false).index==-1);

    TestHome wrap;
    const uint32_t start=0xfffff000;
    wrap.drop(start);
    const uint32_t wrapDue=start+3500+BoilerHold::minimumOffMs;
    assert(wrap.sample(wrapDue-11000,1500,0).index==-1);
    assert(wrap.sample(wrapDue-1,1500,0).index==-1);
    assert(wrap.controller.holds()[0].remainingMs(wrapDue-1)==1);
    assert(wrap.sample(wrapDue,1500,0).on);
}
