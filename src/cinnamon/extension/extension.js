// Marges autour des fenêtres placées en moitiés/quarts (Super+flèches, ou glisser au bord).
// Muffin ne sait pas en mettre et rend carrées les fenêtres qu'il place : on les pose donc
// nous-mêmes comme des fenêtres flottantes, qui gardent leurs coins arrondis.
const Meta = imports.gi.Meta;
const GLib = imports.gi.GLib;
const Main = imports.ui.main;

const GAP = 6;      // même valeur que $gap dans cinnamon.scss

const KEYS = {'push-tile-left': [-1, 0], 'push-tile-right': [1, 0],
              'push-tile-up': [0, -1], 'push-tile-down': [0, 1]};

// une case est [h, v] : -1 = gauche/haut, 1 = droite/bas, 0 = toute la dimension
const CELLS = {
    [Meta.TileMode.LEFT]: [-1, 0], [Meta.TileMode.RIGHT]: [1, 0],
    [Meta.TileMode.TOP]: [0, -1], [Meta.TileMode.BOTTOM]: [0, 1],
    [Meta.TileMode.ULC]: [-1, -1], [Meta.TileMode.URC]: [1, -1],
    [Meta.TileMode.LLC]: [-1, 1], [Meta.TileMode.LRC]: [1, 1],
};

let tiles, floating, idles, signals, watched;

function span(start, size, side) {
    if (side === 0)
        return [start + GAP, size - 2 * GAP];
    const half = Math.floor((size - 3 * GAP) / 2);
    return [side < 0 ? start + GAP : start + size - GAP - half, half];
}

function place(window, cell, saved) {
    const monitor = window.get_monitor();
    const area = window.get_work_area_for_monitor(monitor);
    const [x, width] = span(area.x, area.width, cell[0]);
    const [y, height] = span(area.y, area.height, cell[1]);
    tiles.set(window, {cell, saved, monitor, target: [x, y, width, height], retries: 3});
    window.move_resize_frame(true, x, y, width, height);
}

// Sous Wayland, une taille demandée juste avant par Muffin peut arriver après la nôtre :
// on repose la fenêtre, sans insister si l'application refuse cette taille.
function settle(window) {
    const tile = tiles.get(window);
    if (!tile || !tile.retries || window.get_maximized() || window.is_fullscreen() ||
        window.get_monitor() !== tile.monitor || rectOf(window).join() === tile.target.join())
        return;
    tile.retries--;
    window.move_resize_frame(true, ...tile.target);
}

function rectOf(window) {
    const r = window.get_frame_rect();
    return [r.x, r.y, r.width, r.height];
}

// Les étapes internes déclenchent les sons de Cinnamon : on les tait, et on joue
// nous-mêmes celui que l'action aurait eu sans l'extension.
function quietly(action) {
    const manager = Main.soundManager;
    const own = Object.getOwnPropertyDescriptor(manager, 'play');
    manager.play = () => {};
    try {
        action();
    } finally {
        delete manager.play;
        if (own)
            Object.defineProperty(manager, 'play', own);
    }
}

function canTile(window) {
    return window && window.get_window_type() === Meta.WindowType.NORMAL &&
        !window.is_fullscreen() && window.allows_move() && window.resizeable;
}

// mêmes enchaînements que Cinnamon : gauche puis haut = quart, gauche puis droite = retour
function push(window, [dx, dy]) {
    if (!canTile(window))
        return;
    if (CELLS[window.tile_mode])
        convert(window);
    const maximized = window.get_maximized() === Meta.MaximizeFlags.BOTH;
    const tile = tiles.get(window);
    const [h, v] = tile && !maximized ? tile.cell : [0, 0];

    if (maximized) {
        const saved = tile ? tile.saved : null;
        quietly(() => window.unmaximize(Meta.MaximizeFlags.BOTH));
        Main.soundManager.play('tile');
        place(window, dx ? [dx, 0] : [0, -1], saved);
        return;
    }
    if (h === 0 && v === -1 && dy === -1) {
        quietly(() => window.maximize(Meta.MaximizeFlags.BOTH));
        Main.soundManager.play('tile');
        return;
    }
    const clamp = n => Math.max(-1, Math.min(1, n));
    const cell = [clamp(h + dx), clamp(v + dy)];
    if (tile && cell[0] === h && cell[1] === v)
        return;
    Main.soundManager.play(cell[0] || cell[1] ? 'tile' : 'unmaximize');
    if (cell[0] || cell[1]) {
        place(window, cell, tile ? tile.saved : rectOf(window));
    } else {
        tiles.delete(window);
        restore(window, tile.saved);
    }
}

// taille d'avant, ramenée dans l'écran où se trouve la fenêtre maintenant
// (inconnue si elle était déjà placée avant l'extension : 70 % de l'écran, centrée)
function restore(window, saved) {
    const area = window.get_work_area_for_monitor(window.get_monitor());
    let [x, y, width, height] = saved || [
        area.x + Math.round(area.width * .15), area.y + Math.round(area.height * .15),
        Math.round(area.width * .7), Math.round(area.height * .7)];
    width = Math.min(width, area.width);
    height = Math.min(height, area.height);
    x = Math.max(area.x, Math.min(x, area.x + area.width - width));
    y = Math.max(area.y, Math.min(y, area.y + area.height - height));
    window.move_resize_frame(true, x, y, width, height);
}

// fenêtre placée par Muffin (glissée au bord) : l'enlever de son damier, la poser dans le nôtre
function convert(window) {
    const cell = CELLS[window.tile_mode];
    if (!cell || !canTile(window))
        return;
    const D = Meta.MotionDirection;
    quietly(() => {
        if (cell[0])
            global.display.push_tile(window, cell[0] < 0 ? D.RIGHT : D.LEFT);
        if (cell[1])
            global.display.push_tile(window, cell[1] < 0 ? D.DOWN : D.UP);
    });
    if (window.tile_mode === Meta.TileMode.NONE)
        place(window, cell, floating.get(window) || null);
}

function later(callback) {
    const id = GLib.idle_add(GLib.PRIORITY_HIGH_IDLE, () => {
        idles.delete(id);
        callback();
        return GLib.SOURCE_REMOVE;
    });
    idles.add(id);
}

function watch(window) {
    if (watched.has(window))
        return;
    watched.set(window, [
        window.connect('notify::tile-mode', () => {
            if (CELLS[window.tile_mode])
                later(() => watched.has(window) && convert(window));
        }),
        window.connect('size-changed', () => {
            if (tiles.has(window))
                later(() => settle(window));
        }),
        window.connect('unmanaged', () => forget(window)),
    ]);
}

function forget(window) {
    (watched.get(window) || []).forEach(id => window.disconnect(id));
    watched.delete(window);
    tiles.delete(window);
    floating.delete(window);
}

function init() {}

// Cinnamon peut charger deux fois l'extension si la liste change pendant un chargement :
// une seule instance reste active, la dernière.
function enable() {
    if (global.monboTilesStop)
        global.monboTilesStop();
    global.monboTilesStop = stop;

    tiles = new Map();
    floating = new Map();
    watched = new Map();
    idles = new Set();

    for (const name in KEYS)
        Meta.keybindings_set_custom_handler(name, (display, window) => push(window, KEYS[name]));

    const display = global.display;
    signals = [
        display.connect('window-created', (d, window) => watch(window)),
        // déplacée ou redimensionnée à la souris : elle redevient une fenêtre libre
        display.connect('grab-op-begin', (...args) => {
            const window = args.find(a => a instanceof Meta.Window);
            if (!window)
                return;
            const tile = tiles.get(window);
            floating.set(window, tile && tile.saved || rectOf(window));
            tiles.delete(window);
        }),
        // envoyée sur un autre écran : elle y reprend la même case
        display.connect('window-entered-monitor', (d, index, window) => {
            const tile = tiles.get(window);
            if (tile && tile.monitor !== index)
                later(() => {
                    if (tiles.get(window) === tile && !window.get_maximized() && window.get_monitor() !== tile.monitor)
                        place(window, tile.cell, tile.saved);
                });
        }),
    ];
    for (const actor of global.get_window_actors()) {
        const window = actor.meta_window;
        watch(window);
        if (CELLS[window.tile_mode])
            later(() => watched.has(window) && convert(window));
    }
}

function disable() {
    if (global.monboTilesStop === stop)
        stop();
}

function stop() {
    delete global.monboTilesStop;
    for (const name in KEYS)
        Meta.keybindings_set_custom_handler(name, null);
    signals.forEach(id => global.display.disconnect(id));
    idles.forEach(id => GLib.source_remove(id));
    [...watched.keys()].forEach(forget);
}
