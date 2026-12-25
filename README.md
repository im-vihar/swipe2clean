<p align="center"><picture><source media="(prefers-color-scheme: light)" srcset="assets/wordmark-light.png"><img src="assets/wordmark.png" width="420" alt="swipe2clean"></picture></p>

<p align="center"><img src="assets/screenshot.png" alt="swipe2clean"></p>

<p align="center">tinder for files. swipe left to delete, right to keep.</p>

pick a folder (or drag one in) and it gives you one file at a time. nothing gets deleted while you swipe, it all goes on a list you can check at the end. after that it goes to the recycle bin, so you can still get it back.

## features

- swipe with your mouse, or use the arrow keys. z to undo
- everything you've swiped shows up on the side, click one to put it back
- a subfolder is one card, so you can bin the whole thing. press up if you want to go through it
- shows photos, videos, text and exe icons on the card, and plays audio. you can scrub through videos too
- finds duplicates, even if they have different names
- sort by size, date or name, or only go through installers, videos, old files etc
- remembers what you kept, so you don't get the same files again next time
- there's a permanent delete if you want the space back straight away
- leaves windows, program files and appdata alone

## run

```
pip install -r requirements.txt
python main.py
```

windows only, i used python 3.13.

to build the exe:

```
pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name swipe2clean --icon assets/icon.ico --add-data "index.html;." --add-data "fonts;fonts" main.py
```

made by [vihar modugula](https://vihar.cc)
