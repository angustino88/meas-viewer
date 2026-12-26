#!/bin/sh
# All pictures of all drives, one drive after the other. Start it again to go on after a stop.
cd "$(dirname "$0")" || exit 1
mkdir -p frames
for name in parking city vehicle1 vehicle0 roadworks motorway country_road; do
  env/bin/python world.py $name part=1/1 res=640x360 spp=6 db=1 b=2 tb=4 >> frames/$name.log 2>&1
done
