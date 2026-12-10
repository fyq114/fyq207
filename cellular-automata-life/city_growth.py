"""
城市生长模拟 v3
----------------
地形不再"画"出来，而是按自然规律"长"出来：
  ① 高度场 = 多层随机噪声（山谷、丘陵、平原自己成形）
  ② 水往低处流：从高处出发，一路沿最低点往低走，主干 + 多条支流汇合
  ③ 山在高处、林在湿处、田在近水的低平处（坡缓、有水源才开田）
  ④ 绿地和空地都能开发，但绿地吃掉太多会反过来压制增长
  ⑤ 路随城市一起长：先有街区，才打通街道，再沿路网外扩

按键：空格=暂停  →=单步  -=慢  +=快  r=重来  t=换一片新地形
"""

import heapq
import sys
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import FancyBboxPatch

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei']
plt.rcParams['axes.unicode_minus'] = False

# ================= 世界的基本设定 =================
W, H = 120, 96                      # 一块 120 × 96 的地

WATER, LAND, MOUNTAIN, FARM, GREEN, ROAD, RES, COM, IND = range(9)

NAMES = ['河流', '空地', '山地', '农田', '绿地', '道路', '住宅', '商业', '工业']
COLORS = ['#1f5f8b',   # 河流
          '#26302a',   # 空地
          '#6b7075',   # 山地
          '#7d8f3f',   # 农田
          '#2e8b57',   # 绿地
          '#e3eaf0',   # 道路
          '#ffd166',   # 住宅
          '#ef476f',   # 商业
          '#9b8ec4']   # 工业

BG_COLOR = '#0b1013'
PANEL_COLOR = '#111a1f'
TEXT_COLOR = '#dbe4ea'
SUB_COLOR = '#8fa3b0'
ACCENT = '#7cc4e8'
HILITE = '#ffd479'

# 每次运行都换一个随机种子：打开程序就是一片新地形
SEED = int(np.random.default_rng().integers(1, 900000))

# ================= 画布尺寸 =================
FIG_W, FIG_H = 10.4, 6.9            # 英寸；10.4 × 6.9 ≈ 1040 × 690 像素

UI_LEFT = 1.00                      # 左栏字号倍率
UI_NOTE = 1.00                      # 底栏字号倍率


def FS_L(x):
    return x * UI_LEFT


def FS_B(x):
    return x * UI_NOTE


# ================= 规则里的可调参数 =================
R_DENS = 4                 # 拥挤度用多大窗口（半径，4 → 9×9）
CROWD_START = 0.50         # 局部城区密度超过这个值，开始抑制增长
CROWD_POWER = 0.85         # 抑制力度

DRV_RES = 0.0057           # 每有一个住宅邻居，增长概率加多少（越小长得越慢）
DRV_COM = 0.0113
DRV_IND = 0.0041
DRV_ROAD = 0.0049          # 临路加成
P_TAKEOVER = 0.014         # 核心区住宅被商业挤走的速率
P_CAP = 0.100              # 单格每步最高增长概率（压低它 = 全局减速）

GREEN_LOCAL = 1.15         # 绿地被吃掉的局部惩罚力度
GREEN_GLOBAL_START = 0.20  # 全城吃掉 20% 绿地后开始踩刹车
GREEN_GLOBAL_BRAKE = 0.90  # 最多踩到只剩 10% 的速度

# 道路：不凭空出现，先有主街，然后随城市规模一点点往外接
ROAD_FIRST = 45            # 城区长到这么多格，才铺第一条主街（小村子不修路）
ROAD_FULL = 420            # 城区长到这么多格，修路速度到达满档
ROAD_BASE = 0.040          # 满档时，路边每一格每步长出路来的概率
ROAD_STUB = 0.22           # 从干道上分岔（开新路口）的概率折扣，比直着修慢得多


# ================= 工具函数 =================
def norm(a):
    return (a - a.min()) / (a.max() - a.min() + 1e-9)


def neighbors_sum(mask):
    """每个格子周围 8 格里有几个 True（不绕边界）"""
    p = np.pad(mask.astype(np.int16), 1, mode='constant')
    s = np.zeros_like(mask, dtype=np.int16)
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            if dy == 1 and dx == 1:
                continue
            s += p[dy:dy + H, dx:dx + W]
    return s


def shifted(mask, dy, dx):
    """把 mask 整体挪 (dy,dx)：结果[y,x] = mask[y-dy, x-dx]，空出来的补 False"""
    out = np.zeros_like(mask, dtype=bool)
    y0, y1 = max(0, dy), min(H, H + dy)
    x0, x1 = max(0, dx), min(W, W + dx)
    if y0 < y1 and x0 < x1:
        out[y0:y1, x0:x1] = mask[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return out


def box_mean(mask, r):
    """半径 r 的方形窗口里，True 占的比例（积分图，很快）"""
    a = mask.astype(np.float32)
    I = np.zeros((H + 1, W + 1), np.float32)
    I[1:, 1:] = a.cumsum(0).cumsum(1)
    y0 = np.clip(np.arange(H) - r, 0, H)
    y1 = np.clip(np.arange(H) + r + 1, 0, H)
    x0 = np.clip(np.arange(W) - r, 0, W)
    x1 = np.clip(np.arange(W) + r + 1, 0, W)
    s = I[y1][:, x1] - I[y0][:, x1] - I[y1][:, x0] + I[y0][:, x0]
    area = (y1 - y0)[:, None] * (x1 - x0)[None, :]
    return s / np.maximum(area, 1)


def smooth(a, n=4):
    for _ in range(n):
        p = np.pad(a, 1, mode='edge')
        a = (p[0:H, 0:W] + p[0:H, 1:W + 1] + p[0:H, 2:W + 2]
             + p[1:H + 1, 0:W] + p[1:H + 1, 1:W + 1] + p[1:H + 1, 2:W + 2]
             + p[2:H + 2, 0:W] + p[2:H + 2, 1:W + 1] + p[2:H + 2, 2:W + 2]) / 9.0
    return a


def distance_to(mask, max_d=80):
    """到 mask 的近似曼哈顿距离（多次四邻域传播）"""
    d = np.where(mask, 0.0, 1e6)
    for _ in range(max_d):
        p = np.pad(d, 1, mode='edge')
        d = np.minimum(d, np.minimum(np.minimum(p[0:H, 1:W + 1], p[2:H + 2, 1:W + 1]),
                                     np.minimum(p[1:H + 1, 0:W], p[1:H + 1, 2:W + 2])) + 1)
    return d


# ================= 造地形：分层噪声 =================
def value_noise(rng, cy, cx, octaves=4):
    """多层随机网格插值 —— 像真实的丘陵：大起伏套小起伏"""
    def one(ny, nx):
        g = rng.random((ny + 2, nx + 2))
        yy = np.linspace(0, ny, H, endpoint=False)
        xx = np.linspace(0, nx, W, endpoint=False)
        y0 = yy.astype(int)
        x0 = xx.astype(int)
        fy = (yy - y0)[:, None]
        fx = (xx - x0)[None, :]
        fy = fy * fy * (3 - 2 * fy)          # 平滑插值，避免生硬的方块
        fx = fx * fx * (3 - 2 * fx)
        a = g[y0][:, x0]
        b = g[y0][:, x0 + 1]
        c = g[y0 + 1][:, x0]
        d = g[y0 + 1][:, x0 + 1]
        top = a * (1 - fx) + b * fx
        bot = c * (1 - fx) + d * fx
        return top * (1 - fy) + bot * fy

    out = np.zeros((H, W))
    amp, tot = 1.0, 0.0
    ny, nx = cy, cx
    for _ in range(octaves):
        out += amp * one(ny, nx)
        tot += amp
        amp *= 0.5
        ny *= 2
        nx *= 2
    return out / tot


def fill_depressions(e):
    """把坑填平（优先队列洪水法），保证水从任何一点都能一路往低处流到地图边缘"""
    filled = e.copy()
    seen = np.zeros((H, W), bool)
    pq = []
    for x in range(W):
        for y in (0, H - 1):
            heapq.heappush(pq, (e[y, x], y, x))
            seen[y, x] = True
    for y in range(H):
        for x in (0, W - 1):
            if not seen[y, x]:
                heapq.heappush(pq, (e[y, x], y, x))
                seen[y, x] = True
    while pq:
        h, y, x = heapq.heappop(pq)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < H and 0 <= nx < W and not seen[ny, nx]:
                seen[ny, nx] = True
                filled[ny, nx] = max(e[ny, nx], h)
                heapq.heappush(pq, (filled[ny, nx], ny, nx))
    return filled


def trace_down(e_low, y, x, water, rng, max_len=None):
    """从 (y,x) 出发，每一步走到"最低的邻居"——水往低处流，遇到已有的河就并流"""
    max_len = max_len or 4 * (H + W)
    path = [(y, x)]
    seen = {(y, x)}
    wobble = 0                                  # 在平地上"漫"了多少步（有总预算）
    for _ in range(max_len):
        cur = e_low[y, x]
        cands = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                ny, nx = y + dy, x + dx
                if 0 <= ny < H and 0 <= nx < W and (ny, nx) not in seen:
                    h = e_low[ny, nx]
                    # 斜着走加一点点"代价"，能直走就直走，但不强求
                    cost = h + (0.0002 if (dy and dx) else 0.0) + rng.normal(0, 0.0004)
                    cands.append((cost, h, ny, nx))
        cands.sort()
        best = None
        down = [c for c in cands if c[1] < cur - 1e-4]
        if down:
            # 偶尔走第二顺位的方向，河道就不会笔直得像运河
            k = 0 if (len(down) == 1 or rng.random() < 0.82) else 1
            best = (down[k][2], down[k][3])
        if best is None:
            wobble += 1
            for _, h, ny, nx in cands:
                if h < cur + 0.0018:
                    best = (ny, nx)
                    break
            if best is None or wobble > 70:
                break                               # 走不动了 / 漫太久：就地入湖
        y, x = best
        path.append((y, x))
        seen.add((y, x))
        if water[y, x] or y in (0, H - 1) or x in (0, W - 1):
            break                                   # 汇入大河 / 流到地图外
    return path


def stamp(water, y, x, r=0):
    """在 (y,x) 刻水：r=0 一格；r=1 十字（给河加宽）；r≥2 一小块（湖）"""
    if r <= 0:
        water[y, x] = True
    elif r == 1:
        water[max(0, y - r):y + r + 1, x] = True
        water[y, max(0, x - r):x + r + 1] = True
    else:
        water[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] = True


def paint_path(water, path, r=0):
    """沿路径刻水；斜着走时补一格拐角，河道才不会断成一串点"""
    for i, (y, x) in enumerate(path):
        stamp(water, y, x, r)
        if r == 0 and i:
            py, px = path[i - 1]
            if py != y and px != x:
                water[y, px] = True


def carve_rivers(e_low, rng, n_src=5):
    """先在很多高处"试水"，只留下够长、起点又彼此分开的那几条"""
    water = np.zeros((H, W), bool)

    cand = np.argwhere(e_low > np.percentile(e_low, 76))
    order = rng.permutation(len(cand))[:80]

    tried = []
    for i in order:
        y, x = int(cand[i][0]), int(cand[i][1])
        p = trace_down(e_low, y, x, water, rng)
        if len(p) >= 40:                      # 太短的一律不要（否则地图上全是小短流）
            tried.append(p)
    tried.sort(key=len, reverse=True)

    chosen = []                               # 起点彼此不要挤在一起
    for p in tried:
        y0, x0 = p[0]
        if all((y0 - q[0][0]) ** 2 + (x0 - q[0][1]) ** 2 > 15 ** 2 for q in chosen):
            chosen.append(p)
        if len(chosen) >= n_src:
            break

    # 先刻短的（支流），再刻最长的（主河道）并加宽，汇流处看起来才自然
    for p in reversed(chosen[1:]):
        paint_path(water, p, 0)
    if chosen:
        paint_path(water, chosen[0], 1)

    # 低洼处偶尔积成小湖
    for _ in range(3):
        y = int(rng.integers(8, H - 8))
        x = int(rng.integers(8, W - 8))
        if e_low[y, x] < np.percentile(e_low, 30):
            stamp(water, y, x, 2)
    return water, chosen


# ================= 造世界 =================
def build_world(seed):
    rng = np.random.default_rng(seed)

    # --- 高度场：大起伏 + 小起伏，边缘低（水往外流） ---
    e = value_noise(rng, 2, 3, 5)
    yy = np.linspace(-1, 1, H)[:, None]
    xx = np.linspace(-1, 1, W)[None, :]
    e = norm(norm(e) - 0.20 * (yy ** 2 + xx ** 2))
    e = norm(smooth(e, 1))

    # --- 生态场：另一套噪声，决定森林/湿地 ---
    eco = norm(smooth(value_noise(rng, 3, 4, 3), 2))

    # --- 坡度：高度的梯度 ---
    gy, gx = np.gradient(e * 60.0)
    slope = norm(np.hypot(gx, gy))

    # --- 水：填平坑 → 从高处顺流而下 ---
    low = fill_depressions(e)
    water, paths = carve_rivers(low, rng, n_src=5)

    world = np.full((H, W), LAND, dtype=np.int8)

    # --- 山：高处成山 ---
    mtn = (e > 0.775) & ~water
    world[mtn] = MOUNTAIN

    # --- 林：湿处、坡陡处成林 ---
    green = (~water) & (~mtn) & (((e > 0.52) & (eco > 0.45)) | (eco > 0.72))
    world[green] = GREEN

    # --- 田：只开在近水、平坦、不太湿的低地（河谷平原） ---
    dist_w = distance_to(water, 110)
    farm = ((~water) & (world != MOUNTAIN) & (slope < 0.55) & (e < 0.68)
            & (dist_w < 17) & (eco < 0.66))
    for _ in range(2):                        # 去掉散落的碎田，只留成片的
        farm &= neighbors_sum(farm) >= 5
    world[farm] = FARM

    # --- 河最后盖上（水会切穿山和田） ---
    world[water] = WATER

    # --- 河上不预设任何道路：开局只有山河林田，路要等城市长起来自己修（见 step 里的 bridge） ---

    # --- 可建度：坡缓 + 近水 + 生态不敏感（加权扣分，不是连乘） ---
    dist_water = distance_to(world == WATER, 110)
    water_gain = np.exp(-dist_water / 15.0)
    fit = np.clip(1.0 - 0.72 * slope - 0.42 * eco + 0.30 * water_gain, 0.08, 1.0)

    # --- 种子：找一片"近水 + 又平又开阔"的河谷平原建镇（并离地图边界远一点） ---
    open_ground = ((world == LAND) | (world == GREEN)) & (dist_water < 18)
    near = (world == LAND) & (dist_water < 12)
    inner = np.zeros((H, W), bool)
    inner[14:H - 14, 14:W - 14] = True                  # 靠近边界的角落不建镇
    near &= inner
    open_big = box_mean(open_ground, 14)                # 29×29 里有多少能建的地
    fit_big = box_mean(fit * near, 8)                   # 这一片平均有多好建
    score = open_big * (0.40 + 3.00 * fit_big) + 0.15 * water_gain
    if near.any():
        cy, cx = np.unravel_index(np.argmax(np.where(near, score, -1.0)), score.shape)
    else:
        cy, cx = H // 2, W // 2
    cy, cx = int(cy), int(cx)

    # 镇上先落下几户人家（5×5 一小簇，只落在空地上）
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            y, x = cy + dy, cx + dx
            if 0 <= y < H and 0 <= x < W and world[y, x] == LAND:
                world[y, x] = RES
    if not (world == RES).any():
        world[cy, cx] = RES

    green0 = (world == GREEN)          # 记住"原本的绿地"，用来算被吃掉多少
    return world, fit, green0, rng


# ================= 规则 =================
def step(world, fit, green0, rng):
    res = (world == RES)
    com = (world == COM)
    ind = (world == IND)
    urban = res | com | ind
    road = (world == ROAD)
    is_farm = (world == FARM)

    n_res = neighbors_sum(res)
    n_com = neighbors_sum(com)
    n_ind = neighbors_sum(ind)
    n_urb = neighbors_sum(urban)
    n_road = neighbors_sum(road)

    road_adj = n_road > 0
    # 空地、绿地都能开发；农田基本保留，但城市扩到边上时会少量占用（有路更快）
    dev = (world == LAND) | (world == GREEN) | is_farm

    # ---- 拥挤度：局部城区占比，越高越压抑 ----
    dens = box_mean(urban, R_DENS)
    crowd = np.clip((dens - CROWD_START) / (1.0 - CROWD_START), 0.0, 1.0)

    # ---- 绿地账本：周围原本的绿地有多少已经变成了城市 ----
    eaten = green0 & urban
    g_local = box_mean(eaten, R_DENS)                     # 局部的生态损失
    g_total = eaten.sum() / max(green0.sum(), 1)          # 全城的生态损失
    eco_brake = 1.0 - GREEN_GLOBAL_BRAKE * np.clip(
        (g_total - GREEN_GLOBAL_START) / (1.0 - GREEN_GLOBAL_START), 0.0, 1.0)

    # ---- 租金：人口越密、越靠中心，地价越高 ----
    ys, xs = np.nonzero(urban)
    if len(ys) > 8:
        cy, cx = ys.mean(), xs.mean()
    else:
        cy, cx = H / 2.0, W / 2.0
    d = np.hypot(np.arange(H)[:, None] - cy, np.arange(W)[None, :] - cx)
    center = np.clip(1.0 - d / (0.45 * max(H, W)), 0.0, 1.0) ** 1.4
    rent = 0.55 * dens + 0.45 * center

    # ---- 可建度 + 邻居带动 + 拥挤抑制 + 生态刹车 ----
    drive = DRV_RES * n_res + DRV_COM * n_com + DRV_IND * n_ind
    drive = drive + np.where(road_adj, DRV_ROAD, 0.0)
    p = drive * (0.45 + 0.75 * fit) * (1.0 - CROWD_POWER * crowd) * eco_brake
    p = np.where(is_farm,                        # 农田是软障碍：慢慢啃，不会把城市卡死
                  p * np.where(road_adj, 0.45, 0.13), p)
    p = np.clip(p, 0.0, P_CAP)

    grow = dev & (rng.random((H, W)) < p)

    # ---- 绿地：吃掉越多，周围越难再吃（开发过度会自己刹车） ----
    is_green = (world == GREEN)
    green_ok = rng.random((H, W)) > np.clip(GREEN_LOCAL * g_local, 0.0, 0.80)
    grow &= (~is_green) | green_ok

    # ---- 谁出得起租金：租金高→商业，租金低→工业，中间→住宅 ----
    r1 = rng.random((H, W))
    p_com = np.clip(0.02 + 2.60 * np.maximum(rent - 0.50, 0.0) ** 1.7
                    + 0.07 * np.minimum(n_com, 3) / 3.0, 0.0, 0.80)
    p_ind = np.clip(0.42 - 0.65 * rent, 0.03, 0.45) * (0.55 + 1.20 * (1.0 - fit))

    is_com = grow & (r1 < p_com)
    is_ind = grow & ~is_com & (r1 < p_com + p_ind)

    # ---- 修路：开局一格都没有；城市长到一定规模才修，而且只从街区/已有路网长出来 ----
    r2 = rng.random((H, W))
    n_urb_total = int(urban.sum())
    size_f = float(np.clip((n_urb_total - ROAD_FIRST) / float(ROAD_FULL), 0.0, 1.0))
    road_share = road.sum() / max(n_urb_total, 1)
    road_brake = float(np.clip(1.0 - (road_share - 0.12) / 0.10, 0.06, 1.0))   # 路不能把城市铺满
    new_road = np.zeros((H, W), bool)

    if n_urb_total >= ROAD_FIRST:
        # (a) 顺着已有路往前接：身后是路、身前也是路（补缺口），或紧跟在一段路后面（顺势延长）
        if road.any():
            line_ok = np.zeros((H, W), bool)
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                back = shifted(road, dy, dx)                 # 身后一格是路
                ahead = shifted(road, -dy, -dx)              # 身前也是路 → 补在两者之间
                straight = shifted(road, 2 * dy, 2 * dx)     # 身后连着两格路 → 顺着延长
                line_ok |= back & (ahead | straight)

            rate = ROAD_BASE * (0.12 + 0.88 * size_f) * (1.0 + 0.80 * dens) * road_brake
            near_urb = box_mean(urban, 3) > 0.03             # 城区周边一小圈：路可以先修，房随后跟
            ok_dev = (n_road >= 1) & dev & (near_urb | (n_urb >= 1))
            ok_urb = (n_road >= 1) & urban & (n_urb >= 2)    # 建成区：顺线时少量拆迁
            p_dev = np.where(line_ok, rate, rate * ROAD_STUB)
            new_road = ok_dev & ~grow & (r2 < p_dev)
            new_road |= ok_urb & line_ok & (r2 < rate * 0.06)

        # (b) 还没有路的街区：城市够大了，会打通一条新街，从街区中心一直铺到空地为止
        district = urban & (n_urb >= 7) & (box_mean(road, 7) < 0.004)
        if district.any() and rng.random() < 0.05 * (0.35 + 0.65 * size_f):
            cand = np.argwhere(district)
            y0, x0 = cand[int(rng.integers(len(cand)))]
            y0, x0 = int(y0), int(x0)
            # 四个方向都试一遍：能出城（且够长）的才要；方向随机挑，街才不会全部朝一个方向
            opts = []
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                exit_k = None
                hits_road = 0
                for k in range(1, 27):
                    yy, xx = y0 + dy * k, x0 + dx * k
                    if not (0 <= yy < H and 0 <= xx < W):
                        break
                    if world[yy, xx] in (WATER, MOUNTAIN):
                        break
                    if road[yy, xx]:
                        hits_road += 1
                    if dev[yy, xx]:
                        exit_k = k
                        break
                if exit_k is not None and exit_k >= 4:
                    opts.append((exit_k, dy, dx, hits_road))
            if opts:                                          # 铺不出城的就不修（绝不凭空冒出半截路）
                # 会与已有街道相交的方向权重更高（相交才能连成路网）
                wgt = np.array([1.0 + 3.0 * min(o[3], 1) for o in opts])
                pick = opts[int(rng.choice(len(opts), p=wgt / wgt.sum()))]
                exit_k, dy, dx, _ = pick
                for k in range(0, exit_k + 1):
                    yy, xx = y0 + dy * k, x0 + dx * k
                    if road[yy, xx] or new_road[yy, xx]:
                        continue
                    new_road[yy, xx] = True

    # ---- 桥：路修到河边、对岸有地、附近已是城区，城市才在河面上接一段 ----
    n_dev = neighbors_sum(dev)
    bridge = (world == WATER) & (n_road >= 1) & (n_urb >= 2) & (n_dev >= 2) \
        & (r2 < 0.035 * (0.25 + 0.75 * size_f))

    world[grow] = RES
    world[is_com] = COM
    world[is_ind] = IND
    world[new_road] = ROAD
    world[bridge] = ROAD

    # ---- 租金竞争：只有"最贵的那一小块"能挤走住宅 ----
    n_urb_total = int(urban.sum())
    thr = float(np.percentile(rent[urban], 88)) if n_urb_total > 60 else 1.0
    r3 = rng.random((H, W))
    takeover = res & (rent >= thr) & (r3 < P_TAKEOVER)
    world[takeover] = COM


def city_stats(world):
    return dict(
        res=int((world == RES).sum()), com=int((world == COM).sum()),
        ind=int((world == IND).sum()), road=int((world == ROAD).sum()),
        land=int((world == LAND).sum()), mountain=int((world == MOUNTAIN).sum()),
        farm=int((world == FARM).sum()), green=int((world == GREEN).sum()),
        water=int((world == WATER).sum()),
        pop=int((world == RES).sum()) * 55 + int((world == COM).sum()) * 40)


# ================= 界面 =================
def main():
    fig = plt.figure(figsize=(FIG_W, FIG_H))
    fig.patch.set_facecolor(BG_COLOR)
    ax = fig.add_axes([0.492, 0.300, 0.498, 0.598])
    ax.set_facecolor(BG_COLOR)
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color('#26343c')

    world, fit, green0, rng = build_world(SEED)
    cmap = ListedColormap(COLORS)
    img = ax.imshow(world, cmap=cmap, vmin=-0.5, vmax=len(COLORS) - 0.5,
                    interpolation='none', aspect='auto')

    # ---- 两个面板底框 ----
    rule_panel = FancyBboxPatch((0.010, 0.40), 0.460, 0.57, transform=fig.transFigure,
                                facecolor=PANEL_COLOR, edgecolor='#2f4a57', linewidth=1.2,
                                alpha=0.97, zorder=3, boxstyle='round,pad=0.004')
    note_panel = FancyBboxPatch((0.010, 0.008), 0.978, 0.256, transform=fig.transFigure,
                                facecolor=PANEL_COLOR, edgecolor='#2f4a57', linewidth=1.2,
                                alpha=0.97, zorder=3, boxstyle='round,pad=0.004')
    fig.add_artist(rule_panel)
    fig.add_artist(note_panel)

    LX = 0.026
    BX = 0.028
    TOP = 0.968
    LEFT_FLOOR = 0.288
    BTOP = 0.262
    measure = {}

    # ---- 左栏 ----
    title_t = fig.text(0, 0, '城市生长模拟', fontsize=FS_L(31), color=HILITE, va='top', zorder=6)
    sub_t = fig.text(0, 0, 'v3　地形按自然规律长出来', fontsize=FS_L(15), color=SUB_COLOR,
                     va='top', zorder=6)

    h1 = fig.text(0, 0, '① 地形：山、林、田、河', fontsize=FS_L(17.5), color=ACCENT, va='top', zorder=6)
    b1 = fig.text(0, 0, '高处成山，湿处成林；\n水往低处流，一条主干带几条支流；\n田只开在近水平坦的河谷',
                  fontsize=FS_L(14.5), color=TEXT_COLOR, va='top', zorder=6, linespacing=1.5)

    h2 = fig.text(0, 0, '② 绿地也能建，建多了刹车', fontsize=FS_L(17.5), color=ACCENT,
                  va='top', zorder=6)
    h3 = fig.text(0, 0, '③ 三个区各找各的位置', fontsize=FS_L(17.5), color=ACCENT,
                  va='top', zorder=6)
    b3 = fig.text(0, 0, '住宅自发长；商业抢中心；工业靠水边低地',
                  fontsize=FS_L(14.5), color=TEXT_COLOR, va='top', zorder=6)
    h4 = fig.text(0, 0, '④ 路随城市一起长；太挤就减速', fontsize=FS_L(17.5), color=ACCENT, va='top', zorder=6)

    h5 = fig.text(0, 0, '图例', fontsize=FS_L(16), color=ACCENT, va='top', zorder=6)

    legend_pairs = []
    for name, col in zip(NAMES, COLORS):
        legend_pairs.append((fig.text(0, 0, '■', fontsize=FS_L(16.5), color=col, va='top', zorder=6),
                             fig.text(0, 0, name, fontsize=FS_L(15), color=TEXT_COLOR,
                                      va='top', zorder=6)))

    # ---- 底栏 ----
    note_title = fig.text(0, 0, '这一版是怎么跑的', fontsize=FS_B(16), color=HILITE,
                          va='top', zorder=6)
    hint_t = fig.text(0, 0, '空格=暂停　→=单步　-=慢　+=快　r=重来　t=换地形', fontsize=FS_B(12),
                      color=SUB_COLOR, va='top', zorder=6)
    note_body = fig.text(0, 0,
                         '山形来自三层随机噪声，每次打开都不同；水顺最低处往下流，支流汇进主河；田只开近水平坦处。\n'
                         '周边有住宅、商业或道路就有人来建；绿地也能建，但周边绿地被吃光后很难再批地，人太挤也会刹车。',
                         fontsize=FS_B(13.5), color=TEXT_COLOR, va='top', zorder=6, linespacing=1.55)
    info = fig.text(0, 0, '', fontsize=FS_B(14.5), color=ACCENT, va='top', zorder=6)

    LEFT_TEXTS = [title_t, sub_t, h1, b1, h2, h3, b3, h4, h5] + \
                 [t for pair in legend_pairs for t in pair]
    BOTTOM_TEXTS = [note_title, hint_t, note_body, info]
    ALL_TEXTS = LEFT_TEXTS + BOTTOM_TEXTS
    BASE_FS = {id(t): t.get_fontsize() for t in ALL_TEXTS}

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

    def put(t, x, y, gap=0.008):
        t.set_position((x, y))
        fig.canvas.draw()
        try:
            bb = t.get_window_extent(renderer=fig.canvas.get_renderer())
            h = bb.height / max(fig.canvas.get_width_height()[1], 1)
        except Exception:
            h = t.get_fontsize() * 1.42 / 72.0 / FIG_H
        return y - h - gap

    LEGEND_COLS = 5

    def layout():
        y = TOP
        y = put(title_t, LX, y, 0.008)
        y = put(sub_t, LX, y, 0.020)

        y = put(h1, LX, y, 0.006)
        y = put(b1, LX, y, 0.018)

        y = put(h2, LX, y, 0.014)
        y = put(h3, LX, y, 0.006)
        y = put(b3, LX, y, 0.018)
        y = put(h4, LX, y, 0.018)

        y = put(h5, LX, y, 0.006)

        x0 = LX + 0.004
        step = 0.082
        rows = [legend_pairs[i:i + LEGEND_COLS] for i in range(0, len(legend_pairs), LEGEND_COLS)]
        for row in rows:
            for i, (sw, tx) in enumerate(row):
                sw.set_position((x0 + i * step, y))
                tx.set_position((x0 + i * step + 0.019, y))
            y = put(row[-1][1], x0 + (len(row) - 1) * step + 0.019, y, 0.008)

        rule_panel.set_y(y - 0.008)
        rule_panel.set_height(TOP + 0.018 - (y - 0.008))

        yb = put(note_title, BX, BTOP, 0.010)
        hint_t.set_position((0.430, BTOP))
        yb = put(note_body, BX, yb, 0.008)
        yb = put(info, BX, yb, 0.010)

        measure['bottom'] = yb                      # 记下真实底边（不被 clamp 掩盖）
        note_panel.set_y(0.008)                     # 底栏固定，靠缩字号保证内容不越界
        note_panel.set_height(BTOP + 0.016 - 0.008)

    def relayout(event=None):
        for t in ALL_TEXTS:
            t.set_fontsize(BASE_FS[id(t)])
        shrink(LEFT_TEXTS, 0.418)
        shrink(BOTTOM_TEXTS, 0.860)
        layout()

        for _ in range(8):
            need_b = (BTOP + 0.016) - measure.get('bottom', 0.05)
            room_b = (BTOP + 0.016) - 0.020
            need_l = (TOP + 0.018) - rule_panel.get_y()
            room_l = (TOP + 0.018) - LEFT_FLOOR
            done = True
            if need_b > room_b and need_b > 0:
                f = max(0.60, room_b / need_b) * 0.975
                for t in BOTTOM_TEXTS:
                    t.set_fontsize(max(5.0, t.get_fontsize() * f))
                done = False
            if need_l > room_l and need_l > 0:
                f = max(0.55, room_l / need_l) * 0.98
                for t in LEFT_TEXTS:
                    t.set_fontsize(max(5.0, t.get_fontsize() * f))
                done = False
            if done:
                break
            layout()

    fig.canvas.mpl_connect('resize_event', relayout)
    relayout()

    # ---- 状态与按键 ----
    state = {'running': True, 'step': False, 'frame': 0, 'seed': SEED, 'toast': ''}
    speed = [0.05]
    hold = {'world': world, 'fit': fit, 'green0': green0, 'rng': rng}

    def refresh_stats():
        s = city_stats(hold['world'])
        msg = '第 %d 步　住 %d　商 %d　工 %d　路 %d　人口约 %.1f 万　（地形 #%d）' % (
            state['frame'], s['res'], s['com'], s['ind'], s['road'],
            s['pop'] / 10000.0, state['seed'] % 10000)
        if state['toast']:
            msg = state['toast'] + '　　' + msg
        info.set_text(msg)

    def reset_world(new_terrain=False, announce=True):
        if new_terrain:
            state['seed'] = int(np.random.default_rng().integers(1, 900000))
        w, f, g, r = build_world(state['seed'])
        hold.update(world=w, fit=f, green0=g, rng=r)
        state['frame'] = 0
        state['toast'] = ('已换一片新地形' if new_terrain else '已重来') if announce else ''
        img.set_data(w)
        refresh_stats()
        fig.canvas.draw_idle()

    def on_key(event):
        k = event.key
        if k in (' ', 'space'):
            state['running'] = not state['running']
            state['toast'] = '继续' if state['running'] else '已暂停'
        elif k in ('right', 'n'):
            state['step'] = True
            state['toast'] = ''
        elif k == '-':
            speed[0] = min(1.5, speed[0] * 2)
            state['toast'] = '慢放'
        elif k in ('=', '+'):
            speed[0] = max(0.005, speed[0] / 2)
            state['toast'] = '加速'
        elif k in ('r', 'R'):
            reset_world(False)             # 立刻执行，不靠主循环轮询
            print('已重来：同一片地形，城市清零')
        elif k in ('t', 'T'):
            reset_world(True)
            print('已换新地形，seed =', state['seed'])
        refresh_stats()
        fig.canvas.draw_idle()

    fig.canvas.mpl_connect('key_press_event', on_key)

    # ---- 可选：命令行导出截图   python city_growth.py --save a.png 800 [seed] ----
    if len(sys.argv) >= 3 and sys.argv[1] == '--save':
        path = sys.argv[2]
        n = int(sys.argv[3]) if len(sys.argv) > 3 else 0
        if len(sys.argv) > 4:
            state['seed'] = int(sys.argv[4])
            reset_world(False, announce=False)
        for _ in range(n):
            step(hold['world'], hold['fit'], hold['green0'], hold['rng'])
            state['frame'] += 1
        img.set_data(hold['world'])
        refresh_stats()
        fig.savefig(path, dpi=100, facecolor=BG_COLOR)
        print('saved:', path)
        return

    # ---- 主循环 ----
    while plt.fignum_exists(fig.number):
        if state['running'] or state['step']:
            step(hold['world'], hold['fit'], hold['green0'], hold['rng'])
            img.set_data(hold['world'])
            state['step'] = False
            state['frame'] += 1
            refresh_stats()
        plt.pause(speed[0])


if __name__ == '__main__':
    main()
