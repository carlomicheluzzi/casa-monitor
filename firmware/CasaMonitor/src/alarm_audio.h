#pragma once
#include <atomic>
namespace casa {
class AlarmAudio {
public:
    static constexpr int defaultVolume=80;
    void begin();
    void setAlarm(bool value) {active.store(value);}
    int volume() const {return outputVolume.load();}
    bool saveVolume(int percent);
    void test() {test(volume());}
    void test(int percent) {previewVolume.store(percent);}
    bool available() const {return ready.load();}
private:
    std::atomic<bool> active{false},ready{false};
    std::atomic<int> outputVolume{defaultVolume},previewVolume{-1};
    static void taskEntry(void *self);
    void task();
};
}
