#pragma once
#include "energy_model.h"
#include <algorithm>
#include <cmath>

namespace casa {
struct BoilerRelay {
    bool known=false, on=false;
    std::string tag;
};

struct BoilerAction {
    int index=-1;
    bool on=false;
    double demand=0;
};

class BoilerShedding {
public:
    static constexpr uint32_t minimumOffMs=30*60*1000;

    static bool fresh(const RawMeter &meter,uint32_t now) {
        return meter.online&&meter.local&&meter.valid&&std::isfinite(meter.power)&&meter.maxAgeMs
            &&uint32_t(now-meter.receivedAt)<=std::min(uint32_t(5000),meter.maxAgeMs);
    }

    BoilerAction evaluate(const EnergyConfig &config,const RawReadings &meters,
                          const std::array<BoilerRelay,2> &relays,uint32_t now,bool paused) {
        if(!config.boilerShedding||paused) {
            overload={};
            for(auto &off:pending)off.headroom={};
            return {};
        }
        double total=0;
        for(size_t i=0;i<4;++i) {
            if(!fresh(meters[i],now)||(acted&&uint32_t(now-meters[i].receivedAt)>=uint32_t(now-lastAction))) {
                overload={};
                for(auto &off:pending)off.headroom={};
                return {};
            }
            total+=meters[i].power;
        }
        const bool overloaded=total>config.limit;
        if(!overloaded) {overload={}; tried={};}
        else overload.start(now);
        if(acted&&uint32_t(now-lastAction)<5000)return {};

        BoilerAction drop;
        const auto restoreLimit=config.limit-config.hysteresis;
        for(size_t i=0;i<relays.size();++i) {
            const auto &relay=relays[i];
            const auto &meter=meters[i+4];
            auto &off=pending[i];
            if(!config.boilerWatts[i]||!fresh(meter,now)||!relay.known) {
                off.headroom={};
                continue;
            }
            if(!off.tag.empty()&&(relay.on||relay.tag!=off.tag))off={};
            if(!off.tag.empty()) {
                if(total+off.demand>restoreLimit)off.headroom={};
                else {
                    off.headroom.start(now);
                    if(off.headroom.elapsed(now,10000)&&uint32_t(now-off.at)>=minimumOffMs)
                        return {int(i),true,off.demand};
                }
            }
            if(overload.elapsed(now,3000)&&relay.on&&!tried[i]&&meter.power>=100&&meter.power>drop.demand)
                drop={int(i),false,meter.power};
        }
        return drop;
    }

    const std::string &tag(int i)const{return pending[i].tag;}

    void begin(const BoilerAction &action,uint32_t now) {
        acted=true;lastAction=now;overload={};
        for(auto &off:pending)off.headroom={};
        if(action.on)pending[action.index]={};
        else tried[action.index]=true;
    }

    void confirmOff(const BoilerAction &action,const EnergyConfig &config,const std::string &origin,uint32_t now) {
        const auto i=action.index;
        pending[i]={origin,now,std::max(action.demand,double(config.boilerWatts[i])),{}};
        lastAction=now;
    }

private:
    struct Condition {
        bool active=false;
        uint32_t since=0;
        void start(uint32_t now){if(!active){active=true;since=now;}}
        bool elapsed(uint32_t now,uint32_t duration)const{return active&&uint32_t(now-since)>=duration;}
    };
    struct Pending {
        std::string tag;
        uint32_t at=0;
        double demand=0;
        Condition headroom;
    };
    std::array<Pending,2> pending{};
    std::array<bool,2> tried{};
    Condition overload;
    bool acted=false;
    uint32_t lastAction=0;
};
}
