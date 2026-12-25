<p align="center"><picture><source media="(prefers-color-scheme: light)" srcset="assets/wordmark-light.png"><img src="assets/wordmark.png" width="420" alt="swipe2clean"></picture></p>

<p align="center"><img src="assets/screenshot.png" alt="swipe2clean"></p>

<p align="center">tinder for files. pick a folder, swipe left to delete, right to keep.</p>

## features

- swipe with the mouse, buttons or arrow keys, z to undo
- deletes go on a list first, check it then delete everything at once
- goes to the recycle bin, can restore files or delete permanently
- previews for images, videos, audio, text and code, shows exe icons
- duplicate finder (by hash)
- sort by size, date or name, filters for installers, images, videos, archives, old files
- remembers kept files and the delete list if you close it
- skips windows, program files, appdata and node_modules
- saves to `%APPDATA%\swipe2clean\state.json`
- animations everywhere

## run

```
pip install -r requirements.txt
python main.py
```

windows only. python 3.13.

build the exe:

```
pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name swipe2clean --icon assets/icon.ico --add-data "index.html;." --add-data "fonts;fonts" main.py
```

made by [vihar modugula](https://vihar.cc)
