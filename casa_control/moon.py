"""Local geocentric illumination, adapted from SunCalc v1.9.0 (BSD-2-Clause).

Source: https://github.com/mourner/suncalc/tree/v1.9.0
Copyright (c) 2014, Vladimir Agafonkin. All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:
1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.
THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED.
IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT,
INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE
OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED
OF THE POSSIBILITY OF SUCH DAMAGE.
"""
from math import acos, asin, atan2, cos, pi, sin, tan
import time

RAD = pi/180
NAMES = ['Luna nuova','Falce crescente','Primo quarto','Gibbosa crescente',
         'Luna piena','Gibbosa calante','Ultimo quarto','Falce calante']


def coordinates(longitude, latitude):
    tilt = 23.4397*RAD
    return (atan2(sin(longitude)*cos(tilt)-tan(latitude)*sin(tilt), cos(longitude)),
            asin(sin(latitude)*cos(tilt)+cos(latitude)*sin(tilt)*sin(longitude)))


def phase(at=None):
    at = time.time() if at is None else at
    days = at/86400+2440587.5-2451545
    anomaly = RAD*(357.5291+.98560028*days)
    sun_long = anomaly+RAD*(1.9148*sin(anomaly)+.02*sin(2*anomaly)+.0003*sin(3*anomaly)+102.9372)+pi
    sun_ra, sun_dec = coordinates(sun_long,0)
    moon_anomaly = RAD*(134.963+13.064993*days)
    moon_long = RAD*(218.316+13.176396*days+6.289*sin(moon_anomaly))
    moon_lat = RAD*5.128*sin(RAD*(93.272+13.229350*days))
    moon_ra, moon_dec = coordinates(moon_long,moon_lat)
    distance = 385001-20905*cos(moon_anomaly)
    separation = acos(max(-1,min(1,sin(sun_dec)*sin(moon_dec)+cos(sun_dec)*cos(moon_dec)*cos(sun_ra-moon_ra))))
    incidence = atan2(149598000*sin(separation),distance-149598000*cos(separation))
    angle = atan2(cos(sun_dec)*sin(sun_ra-moon_ra),sin(sun_dec)*cos(moon_dec)-cos(sun_dec)*sin(moon_dec)*cos(sun_ra-moon_ra))
    cycle = (.5+.5*incidence*(-1 if angle<0 else 1)/pi)%1
    fraction = (1+cos(incidence))/2
    index = int((cycle+1/16)*8)%8
    return dict(phase=round(cycle,6),fraction=round(fraction,6),
                illumination_percent=round(fraction*100),name=NAMES[index],index=index,
                waxing=cycle<.5,calculated_at=at,approximate=True)
