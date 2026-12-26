# How the sample videos are made

The videos in the folder above show what a camera behind the windscreen would have seen during the sample recordings. Nothing was
filmed. `backend/app/samples*.py` calculate where everything is at each moment, and write it into the recordings as signals. The scripts
here put the same things into a world in [Blender](https://www.blender.org), and calculate the light in it with Cycles. So a car, a
person or a sign is in the video where the radar and the camera of the car say, at the same time.

Make them again when a drive in `backend/app/samples*.py` changes. `backend/tests/test_samples_video.py` checks that things are in the
right places, in the simple pictures that the generator draws from the same world.

## Steps

Needs Python 3.13 for Blender, the backend as described under **Develop** in the main README, about 5 GB, and some hours: 7200 pictures,
2 to 3 s each with 4 cores. No graphics card is needed.

1. `python3.13 -m venv env && env/bin/pip install bpy==5.3.1 shapely==2.2.0`
2. `python assets.py` downloads the surfaces, skies and trees into `assets/`.
3. Unpack the other downloads:

   | Download | Into |
   |---|---|
   | [BMW27_2.blend.zip](https://download.blender.org/demo/test/BMW27_2.blend.zip) | `dl/bmw/` |
   | The add-on [MPFB](https://extensions.blender.org/add-ons/mpfb/), only for its `data` folder | `dl/mpfb/x/` |
   | [makehuman_system_assets_cc0.zip](http://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip) | `dl/mh/x/` |

4. `env/bin/python car.py` makes one car out of the demo file, without its badges.
5. `PYTHONPATH=../../../backend ../../../backend/.venv/bin/python export.py` writes the drives into `worlds/`.
6. `env/bin/python world.py city t=32,60.4 res=1280x720` takes single pictures, to look at them first.
7. `./render.sh` takes all pictures. After a stop, start it again: it goes on where it was.
8. `../../../backend/.venv/bin/python finish.py ..` adds the glare of the low sun, noise, clock and speed, and writes the videos.

## Files

| File | What it does |
|---|---|
| `export.py` | The world of a drive as numbers, for each picture |
| `world.py` | Road, lines, land, trees and guard rails. It then runs the next ones |
| `street.py` | Streets in a town: lanes for parking, curbs, pavements, side streets, houses, trees and lamps |
| `linden.py` | The trees of the streets |
| `town.py` | Signs |
| `things.py`, `shape.py` | Cars, trucks, the train, posts, traffic lights, and how all of them move |
| `people.py` | People, bicycles, motorcycles and deer |
| `shoot.py` | Sky, air and fog, the camera, and the pictures |
| `kit.py` | Surfaces, and the tools to build all of this |
| `finish.py` | The videos |

## Sources

All of them are CC0, so the videos can be used and shared freely:

- Surfaces, skies, trees, covers in the road and the box: [Poly Haven](https://polyhaven.com)
- The car: the demo file "BMW27" of Mike Pan at [Blender](https://www.blender.org/download/demo-files/)
- Bodies, clothes, skins and hair: [MakeHuman](https://www.makehumancommunity.org). The people do not exist.
