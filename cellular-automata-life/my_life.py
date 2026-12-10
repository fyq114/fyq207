import random
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import FancyBboxPatch

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei']
plt.rcParams['axes.unicode_minus'] = False

W, H = 60, 60
BIRTH = (2,)
SURVIVE = ()

BG_COLOR = '#101820'
CELL_COLOR = '#4ade80'
PANEL_COLOR = '#0b141c'
TEXT_COLOR = '#d6e2ea'
SUB_COLOR = '#8fa3b0'
RULE_COLOR = '#ffd479'
ACCENT = '#9ec5d8'

random.seed(1)
grid = [[1 if random.random() < 0.25 else 0 for x in range(W)] for y in range(H)]

def count_neighbors(g, y, x):
    n = 0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            n += g[(y + dy) % H][(x + dx) % W]
    return n

def next_grid(g):
    new = [[0] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            k = count_neighbors(g, y, x)
            if g[y][x] == 1:
                new[y][x] = 1 if k in SURVIVE else 0
            else:
                new[y][x] = 1 if k in BIRTH else 0
    return new

def fmt(t):
    return '、'.join(str(x) for x in t)

birth_text = ('出生：周围 ' + fmt(BIRTH) + ' 个活 → 变活') if BIRTH else '出生：不会产生新的活细胞'
survive_text = ('存活：周围 ' + fmt(SURVIVE) + ' 个活 → 继续活') if SURVIVE else '存活：活的格子全部会死'

state = {'running': True, 'step': False, 'frame': 0}
speed = [0.3]

def on_key(event):
    if event.key in (' ', 'space'):
        state['running'] = not state['running']
    elif event.key in ('right', 'n'):
        state['step'] = True
    elif event.key == '-':
        speed[0] = min(2.0, speed[0] * 2)
    elif event.key in ('=', '+'):
        speed[0] = max(0.01, speed[0] / 2)

fig = plt.figure(figsize=(11, 8.2))
fig.patch.set_facecolor(BG_COLOR)
ax = fig.add_axes([0.34, 0.22, 0.62, 0.66])
ax.set_facecolor(BG_COLOR)
ax.set_xticks([])
ax.set_yticks([])
cmap = ListedColormap([BG_COLOR, CELL_COLOR])
img = ax.imshow(grid, cmap=cmap, vmin=0, vmax=1, interpolation='none')
fig.canvas.mpl_connect('key_press_event', on_key)

RX = 0.036
BX = 0.036
rule_texts = [
    fig.text(RX, 0.95, '游戏规则', fontsize=12, color=CELL_COLOR, va='top', zorder=6),
    fig.text(RX, 0.90, '■ 绿 = 活　■ 黑 = 空', fontsize=9.5, color=TEXT_COLOR, va='top', zorder=6),
    fig.text(RX, 0.86, '「周围」= 紧挨着的 8 格', fontsize=9.5, color=ACCENT, va='top', zorder=6),
    fig.text(RX, 0.82, birth_text, fontsize=9.5, color=RULE_COLOR, va='top', zorder=6),
    fig.text(RX, 0.78, survive_text, fontsize=9.5, color=RULE_COLOR, va='top', zorder=6),
    fig.text(RX, 0.74, '所有格子同时换，不是轮流换', fontsize=9.5, color=TEXT_COLOR, va='top', zorder=6),
    fig.text(RX, 0.70, '没人指挥，纹路自己长出来', fontsize=9.5, color=TEXT_COLOR, va='top', zorder=6),
]

note_texts = [
    fig.text(BX, 0.17, '看懂这张图', fontsize=11, color=CELL_COLOR, va='top', zorder=6),
    fig.text(BX, 0.13, '这是一张 60×60 的格子网，每格只有两种状态：绿色是「活」，黑色是「空」。', fontsize=9.5, color=TEXT_COLOR, va='top', zorder=6),
    fig.text(BX, 0.09, '每走一步，所有格子同时按左上角那两条规矩，重新决定自己下一步是活还是空。', fontsize=9.5, color=TEXT_COLOR, va='top', zorder=6),
    fig.text(BX, 0.05, '没有任何一格知道全局发生了什么，但成片的纹路会自己长出来 —— 这就叫「自组织」。', fontsize=9.5, color=TEXT_COLOR, va='top', zorder=6),
]
info = fig.text(BX, 0.02, '现在：第 00 步　活细胞 0000 / 3600（00%）　本步 +00　运行中　｜　空格=暂停　→=单步　-=慢　+=快', fontsize=10, color=CELL_COLOR, va='top', zorder=6)

rule_panel = FancyBboxPatch((0.022, 0.66), 0.30, 0.32, transform=fig.transFigure,
                            facecolor=PANEL_COLOR, edgecolor=CELL_COLOR, linewidth=0.8,
                            alpha=0.96, zorder=4, boxstyle='round,pad=0.004')
note_panel = FancyBboxPatch((0.022, 0.01), 0.956, 0.19, transform=fig.transFigure,
                            facecolor=PANEL_COLOR, edgecolor=CELL_COLOR, linewidth=0.8,
                            alpha=0.96, zorder=4, boxstyle='round,pad=0.004')
fig.add_artist(rule_panel)
fig.add_artist(note_panel)

def shrink(texts, max_frac):
    fig.canvas.draw()
    try:
        r = fig.canvas.get_renderer()
    except Exception:
        return
    limit = fig.canvas.get_width_height()[0] * max_frac
    for t in texts:
        s = t.get_fontsize()
        while t.get_window_extent(renderer=r).width > limit and s > 5.0:
            s -= 0.2
            t.set_fontsize(s)

def stack(texts, x, top, gap_pt):
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    hpx = fig.canvas.get_width_height()[1]
    y = top
    for t in texts:
        t.set_position((x, y))
        bb = t.get_window_extent(renderer=r)
        y -= (bb.height + gap_pt) / hpx
    return y + gap_pt / hpx

def block_px(texts, gap_pt):
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    return sum(t.get_window_extent(renderer=r).height + gap_pt for t in texts)

def fit_block(texts, max_w_frac, max_h_frac, gap_pt):
    shrink(texts, max_w_frac)
    limit = fig.canvas.get_width_height()[1] * max_h_frac
    while block_px(texts, gap_pt) > limit:
        if all(t.get_fontsize() <= 5.0 for t in texts):
            break
        for t in texts:
            t.set_fontsize(max(5.0, t.get_fontsize() - 0.3))

def layout(event=None):
    fit_block(rule_texts, 0.245, 0.270, 5.0)
    fit_block(note_texts + [info], 0.895, 0.150, 5.5)
    hpx = fig.canvas.get_width_height()[1]
    pad = 10.0 / hpx
    rb = max(stack(rule_texts, RX, 0.962, 5.0) - pad, 0.010)
    rule_panel.set_y(rb)
    rule_panel.set_height(0.972 - rb)
    nb = max(stack(note_texts + [info], BX, 0.180, 5.5) - pad, 0.008)
    note_panel.set_y(nb)
    note_panel.set_height(0.190 - nb)
    fig.canvas.draw()

fig.canvas.mpl_connect('resize_event', layout)
layout()

prev_alive = sum(map(sum, grid))

while plt.fignum_exists(fig.number):
    if state['running'] or state['step']:
        grid = next_grid(grid)
        img.set_data(grid)
        state['step'] = False
        state['frame'] += 1
        alive = sum(map(sum, grid))
        pct = 100 * alive / (W * H)
        info.set_text('现在：第 %d 步　活细胞 %d / %d（%.0f%%）　本步 %+d　运行中　｜　空格=暂停　→=单步　-=慢　+=快'
                      % (state['frame'], alive, W * H, pct, alive - prev_alive))
        prev_alive = alive
    plt.pause(speed[0])
