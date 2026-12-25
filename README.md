# Dither Dispatch

What do you do when you can't have every colour? This turns a photo into cross-stitch using thread you can actually buy, and shows what happens to a film when it's squeezed into a GIF.

![A photo of a striped bowl being sewn, one thread at a time](docs/images/sewing.webp)

**Try it:** download [stitch/index.html](stitch/index.html) and open it. It's one file, it works offline, and your photo never leaves your computer.

## Stitch it

Pick a photo, or use your own. It chooses the reels of thread, plans the sewing, and gives you two things to take away: a file an embroidery machine can read, and a chart for sewing it by hand.

The hard part isn't the colours. Every time the needle has to move without sewing, the machine stops, cuts the thread, moves and starts again. So the order matters. For the striped bowl, 90 crosses wide with 14 reels:

|  | Row by row, like a printer | In one go |
| --- | ---: | ---: |
| Cuts | 978 | 243 |
| Time at the machine | 2 h 20 | 60 min |

It does that by treating each patch of colour as a puzzle: go along every line without lifting the thread. Where a patch has dead ends, it pairs up the nearest ones and sews the short way between them twice.

## Not many colours

The other half is about film. A GIF gets at most 256 colours at a time. This takes two real clips from Blender Studio's *Coffee Run*, squeezes them different ways, and lets you slide between the real thing and the squeezed one on any frame, press on any dot, and see how far out of step the timing gets.

![A film frame, half real and half with only 31 colours](docs/images/film.webp)

| Film | Colours picked | In between | Size | How wrong |
| --- | --- | --- | ---: | ---: |
| Restaurant | 32, once | dotted | 1.46 MB | 104 |
| Restaurant | 32, once | nothing | 1.24 MB | 100 |
| Restaurant | 32, every frame | dotted | 1.77 MB | 57 |
| Restaurant | 64, once | mistakes passed on | 2.85 MB | 95 |
| Café | 32, once | dotted | 0.88 MB | 91 |
| Café | 32, every frame | nothing | 1.63 MB | 112 |

"How wrong" is the average squared difference per dot. Picking new colours for every frame nearly halved it for the restaurant, and made the café worse. Lower isn't always nicer to look at, either: the dotted ones score worse and look smoother.

## Run it

Python 3.11 or newer.

```sh
python -m pip install -r requirements-lock.txt
python run.py --port 8916
```

Then open <http://127.0.0.1:8916>. The single-picture page is at `/legacy`.

<details>
<summary>Good to know</summary>

- Threads are chosen in CIELAB, where distance is close to how different two colours look. It adds the most helpful reel one at a time, then keeps swapping until no swap helps.
- Photos are shrunk in linear light, so fine stripes don't go dark. Colours are pushed a little bolder than the photo, because thread looks duller than a screen.
- The path is an Euler trail (Hierholzer's walk) over the graph of arms. Dead ends are paired nearest first, which is good but not always the shortest. Patches are then joined nearest first too.
- The machine file is Tajima DST: three bytes a move, up to 12.1 mm each way. DST doesn't store colours, so load the reels in the order the page lists them.
- The time is an estimate: 700 stitches a minute, 6 seconds a cut, a minute and a half to change a reel by hand. It hasn't been tried on a real machine, so sew it on scrap first.
- Film squeezing is done by FFmpeg. The planning, checking, job queue and pages are this project's own.
- The film clips don't say which colour system they use, so it assumes the usual one for HD (BT.709).

More detail: [how the film side works](docs/ARCHITECTURE.md), [running it](docs/RUNBOOK.md), [what it trusts](docs/THREAT_MODEL.md), [where everything came from](docs/PROVENANCE.md), [the single-picture page](docs/LEGACY.md).

</details>

## Checking it

```sh
node --test stitch/stitch.test.js tests/*.js
python -m unittest discover -s tests
```

- Every arm of every cross is sewn, nothing extra is, and the thread never lifts inside a patch.
- [pyembroidery](https://github.com/EmbroidePy/pyembroidery), a separate program, reads the machine file for all four photos and finds every needle hole where it was planned, and the same number of cuts.
- Every dot of all 958 squeezed film frames is decoded by two programs, FFmpeg and Pillow, and they have to agree. [A separate script](scripts/reconcile.py) that shares no code works the scores out again.
- Killing the app halfway through a job stops FFmpeg too, and never leaves a half-finished GIF behind.

## Licences

Code: [MIT](LICENSE). Film: **(CC) Blender Foundation | studio.blender.org**, [CC BY 4.0](sources/CC-BY-4.0.txt), and so are the GIFs made from it. Photos: The Metropolitan Museum of Art, CC0. Thread colours: pyembroidery, MIT. Fonts: Pixelify Sans and Hind, OFL.
