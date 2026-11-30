TEA MAKER
Run: python3 main.py (or python3 website.py).
Both launch the same page: http://localhost:8000/JScratch/canvas.html
Mac: Chrome/Chromium window. Pi: Chromium kiosk on SPI-1.
The JScratch stage is 480 x 320 logical pixels and scales with its window.

Mouse/touch: tap arrows, swipe the card, Continue through beverage/sugar/size, then Submit.
The Python server appends one JSON order per line to JScratch/results.txt.
Example: {"beverage":"syrup1","sugar":50,"size":"medium"}
The browser save bridge is JScratch/js/tea-order.js. Touch input is js/tea-pointer.js.
Menu program: JScratch/program/begin.js. Costumes: JScratch/images/tea/.

Original hardware drivers, wiring notes, assets and circuits are retained for the Pi.
JScratch runtime, documentation and optional visual editor are retained.
Old web-interface and unused game/menu art are archived beside final in final-cleanup-backups.
