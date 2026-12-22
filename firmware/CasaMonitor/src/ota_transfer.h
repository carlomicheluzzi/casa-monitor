#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>

namespace casa {
enum class TransferResult { Complete, Interrupted, TimedOut, Unsafe };

// A TLS record may arrive in pieces. Never treat a temporary lack of bytes
// as EOF, and bound both silence and total transfer time (even across wrap).
template<class Client, class Clock, class Safe, class Progress, class Yield>
TransferResult downloadImage(Client &client,uint8_t *image,size_t size,Clock now,Safe safe,Progress progress,Yield pause){
    const uint32_t start=now();
    uint32_t last=start;
    size_t received=0;
    while(received<size){
        if(!safe())return TransferResult::Unsafe;
        const uint32_t at=now();
        if(uint32_t(at-last)>=15000||uint32_t(at-start)>=180000)return TransferResult::TimedOut;
        const int available=client.available();
        if(available<=0){
            if(!client.connected())return TransferResult::Interrupted;
            pause();
            continue;
        }
        const size_t count=std::min({size_t(available),size-received,size_t(4096)});
        const int n=client.read(image+received,count);
        if(n<=0){pause();continue;}
        received+=size_t(n);
        last=now();
        progress(received);
    }
    return safe()?TransferResult::Complete:TransferResult::Unsafe;
}
}
