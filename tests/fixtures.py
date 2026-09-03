"""Small charts built to hit the things that have actually broken before."""

import json
import os


def write_mc(folder, name, **over):
    """A minimal 4K Malody chart, with pieces swapped in per test."""
    chart = {
        'meta': {
            'mode': 0,
            'creator': 'mapper',
            'background': 'bg.jpg',
            'version': 'Normal',
            'preview': 4000,
            'song': {'title': 'Song', 'artist': 'Artist',
                     'titleorg': '曲', 'artistorg': 'アーティスト'},
            'mode_ext': {'column': 4},
        },
        'time': [{'beat': [0, 0, 1], 'bpm': 120}],
        'note': [
            {'beat': [1, 0, 4], 'column': 0},
            {'beat': [2, 0, 4], 'column': 1},
            {'beat': [3, 0, 4], 'column': 2},
            {'beat': [4, 0, 4], 'column': 3, 'endbeat': [6, 0, 4]},   # long note
            {'beat': [0, 0, 1], 'sound': 'song.mp3', 'vol': 100, 'offset': 0, 'type': 1},
        ],
    }
    for section, value in over.items():
        if isinstance(value, dict) and isinstance(chart.get(section), dict):
            chart[section].update(value)
        else:
            chart[section] = value

    path = os.path.join(folder, name)
    with open(path, 'w', encoding='utf-8') as fp:
        json.dump(chart, fp)
    return path


OSU = """osu file format v14

[General]
AudioFilename: song.mp3
AudioLeadIn: 0
PreviewTime: 600000

[Metadata]
Title:Song
Artist:Artist
Creator:mapper
Version:Normal
Tags:original tags
BeatmapID:12345
BeatmapSetID:999

[Difficulty]
HPDrainRate:7
CircleSize:4
OverallDifficulty:8

[Events]
0,0,"bg.jpg",0,0
Video,1200000,"v.mp4"
2,600000,660000
Sprite,Foreground,Centre,"s.png",320,240
 F,0,600000,660000,0,1
 M,0,600000,,320,240
 L,1200000,4
  F,0,0,500,1,0
 T,HitSoundClap,600000,900000
Animation,Foreground,Centre,"a.png",320,240,8,100,LoopForever
Sample,1200000,0,"hit.wav",70

[TimingPoints]
1200000,272.72727272727275,4,1,0,60,1,0
1400000,-125,4,1,0,60,0,0

[HitObjects]
64,192,1200000,1,0,0:0:0:0:
192,192,1300000,128,0,1400000:0:0:0:0:
256,192,1500000,8,0,1600000,0:0:0:0:
"""


def write_osu(folder, name='Artist - Song (mapper) [Normal].osu', text=OSU):
    path = os.path.join(folder, name)
    with open(path, 'w', encoding='utf-8') as fp:
        fp.write(text)
    return path


def sections_of(path):
    """[Section] -> its lines, for asserting against an .osu we wrote."""
    import core
    return {name: lines for name, lines in core.read_osu(path)}
