# swipe2clean

tinder for files. pick a folder, swipe through everything in it one card at a time, delete what you don't need.

left = delete (recycle bin, not gone forever), right = keep. drag the card, use the buttons, or arrow keys. z undoes.

## features

- card per file with preview, size, date and age, biggest first (or oldest / newest / name)
- image previews, file-type icons for everything else
- open the file or show it in explorer without leaving the card
- running total of space freed
- duplicates tab: finds exact copies by hash, delete extras and keep the first
- nothing is hard-deleted, everything goes to the recycle bin

## run it

```
pip install pywebview
python main.py
```

windows, python 3.10+. by [vihar modugula](https://vihar.cc)
