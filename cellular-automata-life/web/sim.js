/*
 * 城市生长模拟 · 手机网页版 —— 纯逻辑层
 * ------------------------------------------------------------
 * 与桌面版 city_growth.py 的规则一一对应，只是把 numpy 换成手写循环：
 *   ① 地形：多层噪声 → 高处成山、湿处成林 → 填洼 → 水顺最低处往下流 → 田开在近水平地
 *   ② 城市：住宅自发长、商业抢中心、工业靠水，绿地被吃多了会刹车
 *   ③ 道路：城区够大才修，先打通街区，再沿路网延伸，不凭空出现
 *   ④ 灾害：地震（圆）/ 洪水（顺低洼）/ 火灾（逐帧蔓延，路和水是防火带）
 *
 * 网格 96×72（桌面版是 120×96），格子变粗，手指点得准。
 */

var W = 96, H = 72, N = W * H;

/* ---------------- 格子类型与配色 ---------------- */
var WATER = 0, LAND = 1, MOUNTAIN = 2, FARM = 3, GREEN = 4,
    ROAD = 5, RES = 6, COM = 7, IND = 8, RUBBLE = 9, ONFIRE = 10;

var COLORS = ['#1f5f8b', '#26302a', '#6b7075', '#7d8f3f', '#2e8b57',
              '#e3eaf0', '#ffd166', '#ef476f', '#9b8ec4', '#6d5039', '#ff7a18'];
var NAMES = ['河流', '空地', '山地', '农田', '绿地', '道路', '住宅', '商业', '工业', '废墟', '着火'];

/* ---------------- 可调参数 ---------------- */
var R_DENS = 3;              // 拥挤度窗口半径
var CROWD_START = 0.50;
var CROWD_POWER = 0.85;

var DRV_RES = 0.0057;
var DRV_COM = 0.0113;
var DRV_IND = 0.0041;
var DRV_ROAD = 0.0049;
var P_TAKEOVER = 0.014;
var P_CAP = 0.100;

var GREEN_LOCAL = 1.15;
var GREEN_GLOBAL_START = 0.20;
var GREEN_GLOBAL_BRAKE = 0.90;

var ROAD_FIRST = 45;
var ROAD_FULL = 420;
var ROAD_BASE = 0.040;
var ROAD_STUB = 0.22;

var QUAKE_R = 7;
var FLOOD_R = 10;
var FLOOD_DROP = 0.090;
var FLOOD_THIN = 0.48;
var FIRE_R = 9;
var FIRE_SPREAD = 0.45;
var FIRE_LIFE = 3;
var RUBBLE_CLEAR = 0.035;
var RUBBLE_FADE = 0.006;

var DIS_CN = { quake: '地震', flood: '洪水', fire: '火灾' };
var DIS_R = { quake: QUAKE_R, flood: FLOOD_R, fire: FIRE_R };

/* ---------------- 随机数：可复现的 mulberry32 ---------------- */
function RNG(seed) {
  this.s = (seed >>> 0) || 1;
}
RNG.prototype.next = function () {
  this.s = (this.s + 0x6D2B79F5) >>> 0;
  var t = this.s;
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
RNG.prototype.int = function (n) { return Math.floor(this.next() * n); };
RNG.prototype.normal = function (mu, sd) {
  var u = 0, v = 0;
  while (u === 0) u = this.next();
  while (v === 0) v = this.next();
  return mu + sd * Math.sqrt(-2 * Math.log(u)) * Math.cos(6.283185307179586 * v);
};

/* ---------------- 基础工具 ---------------- */
function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }

function norm(a) {
  var mn = Infinity, mx = -Infinity, i;
  for (i = 0; i < N; i++) { if (a[i] < mn) mn = a[i]; if (a[i] > mx) mx = a[i]; }
  var d = mx - mn + 1e-9, o = new Float32Array(N);
  for (i = 0; i < N; i++) o[i] = (a[i] - mn) / d;
  return o;
}

/* 8 邻域计数（不绕边界）：先横后竖，两次一维卷积 */
function neighborsSum(m) {
  var tmp = new Int16Array(N), s = new Int16Array(N), y, x, row;
  for (y = 0; y < H; y++) {
    row = y * W;
    for (x = 0; x < W; x++) {
      tmp[row + x] = m[row + x] + (x > 0 ? m[row + x - 1] : 0) + (x < W - 1 ? m[row + x + 1] : 0);
    }
  }
  for (y = 0; y < H; y++) {
    row = y * W;
    var upRow = y > 0 ? (y - 1) * W : -1;
    var dnRow = y < H - 1 ? (y + 1) * W : -1;
    for (x = 0; x < W; x++) {
      var su = upRow >= 0 ? tmp[upRow + x] : 0;
      var sd = dnRow >= 0 ? tmp[dnRow + x] : 0;
      s[row + x] = su + sd + tmp[row + x] - m[row + x];
    }
  }
  return s;
}

/* 方形窗口内 True 占比（积分图） */
function boxMean(m, r) {
  var I = new Float32Array((H + 1) * (W + 1)), y, x, rs, s;
  for (y = 0; y < H; y++) {
    rs = 0;
    for (x = 0; x < W; x++) {
      rs += m[y * W + x];
      I[(y + 1) * (W + 1) + (x + 1)] = I[y * (W + 1) + (x + 1)] + rs;
    }
  }
  var out = new Float32Array(N);
  for (y = 0; y < H; y++) {
    var y0 = Math.max(0, y - r), y1 = Math.min(H, y + r + 1);
    var r0 = y0 * (W + 1), r1 = y1 * (W + 1);
    for (x = 0; x < W; x++) {
      var x0 = Math.max(0, x - r), x1 = Math.min(W, x + r + 1);
      s = I[r1 + x1] - I[r0 + x1] - I[r1 + x0] + I[r0 + x0];
      out[y * W + x] = s / Math.max((y1 - y0) * (x1 - x0), 1);
    }
  }
  return out;
}

/* 3×3 均值平滑，边缘夹取 */
function smooth(a, times) {
  var cur = a, k, y, x, i, o, t;
  for (k = 0; k < times; k++) {
    t = new Float32Array(N);
    for (y = 0; y < H; y++) {
      for (x = 0; x < W; x++) {
        var sum = 0, cnt = 0;
        for (var dy = -1; dy <= 1; dy++) {
          var yy = y + dy; if (yy < 0) yy = 0; else if (yy > H - 1) yy = H - 1;
          for (var dx = -1; dx <= 1; dx++) {
            var xx = x + dx; if (xx < 0) xx = 0; else if (xx > W - 1) xx = W - 1;
            sum += cur[yy * W + xx]; cnt++;
          }
        }
        t[y * W + x] = sum / cnt;
      }
    }
    cur = t;
  }
  return cur;
}

/* 到最近 mask 的曼哈顿距离（多源 BFS） */
function distanceTo(mask, maxD) {
  var d = new Float32Array(N), q = new Int32Array(N * 4);
  var qs = 0, qe = 0, i;
  for (i = 0; i < N; i++) { if (mask[i]) { d[i] = 0; q[qe++] = i; } else { d[i] = 1e6; } }
  while (qs < qe) {
    i = q[qs++];
    var y = (i / W) | 0, x = i % W, dv = d[i] + 1;
    if (dv > maxD) continue;
    if (y > 0 && d[i - W] > dv) { d[i - W] = dv; q[qe++] = i - W; }
    if (y < H - 1 && d[i + W] > dv) { d[i + W] = dv; q[qe++] = i + W; }
    if (x > 0 && d[i - 1] > dv) { d[i - 1] = dv; q[qe++] = i - 1; }
    if (x < W - 1 && d[i + 1] > dv) { d[i + 1] = dv; q[qe++] = i + 1; }
  }
  return d;
}

function percentile(arr, p) {
  var a = Array.prototype.slice.call(arr).sort(function (x, y) { return x - y; });
  if (!a.length) return 0;
  var k = (a.length - 1) * p / 100, lo = Math.floor(k), hi = Math.ceil(k);
  return lo === hi ? a[lo] : a[lo] + (a[hi] - a[lo]) * (k - lo);
}

/* ---------------- 地形：分层噪声 ---------------- */
function valueNoise(rng, cy, cx, octaves) {
  var out = new Float32Array(N);
  var amp = 1, tot = 0, ny = cy, nx = cx, o;
  for (o = 0; o < octaves; o++) {
    var gw = nx + 2, g = new Float32Array((ny + 2) * gw), i;
    for (i = 0; i < g.length; i++) g[i] = rng.next();
    for (var y = 0; y < H; y++) {
      var ty = y * ny / H, y0 = Math.floor(ty);
      if (y0 > ny - 1) y0 = ny - 1;
      var fy = ty - y0; fy = fy * fy * (3 - 2 * fy);
      for (var x = 0; x < W; x++) {
        var tx = x * nx / W, x0 = Math.floor(tx);
        if (x0 > nx - 1) x0 = nx - 1;
        var fx = tx - x0; fx = fx * fx * (3 - 2 * fx);
        var i00 = y0 * gw + x0, i10 = i00 + gw;
        var top = g[i00] * (1 - fx) + g[i00 + 1] * fx;
        var bot = g[i10] * (1 - fx) + g[i10 + 1] * fx;
        out[y * W + x] += amp * (top * (1 - fy) + bot * fy);
      }
    }
    tot += amp; amp *= 0.5; ny *= 2; nx *= 2;
  }
  for (i = 0; i < N; i++) out[i] /= tot;
  return out;
}

/* 填洼：保证从任何一点都能一路往低处流到地图边缘 */
function fillDepressions(e) {
  var filled = Float32Array.from(e), seen = new Uint8Array(N);
  var hh = new Float32Array(N + 1), hi = new Int32Array(N + 1), n = 0;
  function push(h, i) {
    n++; var k = n; hh[k] = h; hi[k] = i;
    while (k > 1) {
      var p = k >> 1;
      if (hh[p] <= hh[k]) break;
      var th = hh[p]; hh[p] = hh[k]; hh[k] = th;
      var ti = hi[p]; hi[p] = hi[k]; hi[k] = ti;
      k = p;
    }
  }
  function pop() {
    var top = hi[1];
    hh[1] = hh[n]; hi[1] = hi[n]; n--;
    var k = 1;
    while (true) {
      var l = k << 1, r = l + 1, m = k;
      if (l <= n && hh[l] < hh[m]) m = l;
      if (r <= n && hh[r] < hh[m]) m = r;
      if (m === k) break;
      var th = hh[m]; hh[m] = hh[k]; hh[k] = th;
      var ti = hi[m]; hi[m] = hi[k]; hi[k] = ti;
      k = m;
    }
    return top;
  }
  var x, y;
  for (x = 0; x < W; x++) {
    push(e[x], x); seen[x] = 1;
    push(e[(H - 1) * W + x], (H - 1) * W + x); seen[(H - 1) * W + x] = 1;
  }
  for (y = 0; y < H; y++) {
    if (!seen[y * W]) { push(e[y * W], y * W); seen[y * W] = 1; }
    if (!seen[y * W + W - 1]) { push(e[y * W + W - 1], y * W + W - 1); seen[y * W + W - 1] = 1; }
  }
  while (n > 0) {
    var c = pop();
    var h = filled[c], cy = (c / W) | 0, cx = c % W;
    if (cy > 0 && !seen[c - W]) { seen[c - W] = 1; filled[c - W] = Math.max(e[c - W], h); push(filled[c - W], c - W); }
    if (cy < H - 1 && !seen[c + W]) { seen[c + W] = 1; filled[c + W] = Math.max(e[c + W], h); push(filled[c + W], c + W); }
    if (cx > 0 && !seen[c - 1]) { seen[c - 1] = 1; filled[c - 1] = Math.max(e[c - 1], h); push(filled[c - 1], c - 1); }
    if (cx < W - 1 && !seen[c + 1]) { seen[c + 1] = 1; filled[c + 1] = Math.max(e[c + 1], h); push(filled[c + 1], c + 1); }
  }
  return filled;
}

/* 从一点出发，每步走到最低的邻居；遇到已有的河就并流 */
function traceDown(eLow, sy, sx, water, rng, maxLen) {
  maxLen = maxLen || 4 * (H + W);
  var path = [sy * W + sx], seen = {}, wobble = 0;
  seen[sy * W + sx] = 1;
  var y = sy, x = sx, step;
  for (step = 0; step < maxLen; step++) {
    var cur = eLow[y * W + x], cands = [], dy, dx;
    for (dy = -1; dy <= 1; dy++) {
      for (dx = -1; dx <= 1; dx++) {
        if (dy === 0 && dx === 0) continue;
        var ny = y + dy, nx = x + dx;
        if (ny < 0 || ny >= H || nx < 0 || nx >= W) continue;
        if (seen[ny * W + nx]) continue;
        var h = eLow[ny * W + nx];
        var cost = h + ((dy && dx) ? 0.0002 : 0) + rng.normal(0, 0.0004);
        cands.push([cost, h, ny, nx]);
      }
    }
    cands.sort(function (a, b) { return a[0] - b[0]; });
    var best = null;
    var down = cands.filter(function (c) { return c[1] < cur - 1e-4; });
    if (down.length) {
      var k = (down.length === 1 || rng.next() < 0.82) ? 0 : 1;
      best = [down[k][2], down[k][3]];
    }
    if (!best) {
      wobble++;
      for (var i = 0; i < cands.length; i++) {
        if (cands[i][1] < cur + 0.0018) { best = [cands[i][2], cands[i][3]]; break; }
      }
      if (!best || wobble > 70) break;
    }
    y = best[0]; x = best[1];
    path.push(y * W + x);
    seen[y * W + x] = 1;
    if (water[y * W + x] || y === 0 || y === H - 1 || x === 0 || x === W - 1) break;
  }
  return path;
}

/* 在 (y,x) 刻水：r=0 一格；r=1 十字加宽；r>=2 一小块湖 */
function stamp(water, y, x, r) {
  var i;
  if (!r || r <= 0) { water[y * W + x] = 1; return; }
  if (r === 1) {
    for (i = Math.max(0, y - 1); i <= Math.min(H - 1, y + 1); i++) water[i * W + x] = 1;
    for (i = Math.max(0, x - 1); i <= Math.min(W - 1, x + 1); i++) water[y * W + i] = 1;
  } else {
    for (var yy = Math.max(0, y - r); yy <= Math.min(H - 1, y + r); yy++)
      for (var xx = Math.max(0, x - r); xx <= Math.min(W - 1, x + r); xx++) water[yy * W + xx] = 1;
  }
}

function paintPath(water, path, r) {
  for (var i = 0; i < path.length; i++) {
    var y = (path[i] / W) | 0, x = path[i] % W;
    stamp(water, y, x, r);
    if (!r && i) {
      var py = (path[i - 1] / W) | 0, px = path[i - 1] % W;
      if (py !== y && px !== x) water[y * W + px] = 1;   // 斜步补拐角，河道才不断成点
    }
  }
}

/* 先在很多高处试水，只留够长、起点又彼此分开的那几条 */
function carveRivers(eLow, rng, nSrc) {
  var water = new Uint8Array(N);
  var cand = [], i;
  var p76 = percentile(eLow, 76);
  for (i = 0; i < N; i++) if (eLow[i] > p76) cand.push(i);

  // 随机洗牌后取前 80 个起点
  for (i = cand.length - 1; i > 0; i--) {
    var j = rng.int(i + 1), t = cand[i]; cand[i] = cand[j]; cand[j] = t;
  }
  var tries = cand.slice(0, 80), tried = [];
  for (i = 0; i < tries.length; i++) {
    var y = (tries[i] / W) | 0, x = tries[i] % W;
    var p = traceDown(eLow, y, x, water, rng);
    if (p.length >= 32) tried.push(p);
  }
  tried.sort(function (a, b) { return b.length - a.length; });

  var chosen = [];
  for (i = 0; i < tried.length; i++) {
    var y0 = (tried[i][0] / W) | 0, x0 = tried[i][0] % W, ok = true;
    for (var k = 0; k < chosen.length; k++) {
      var qy = (chosen[k][0] / W) | 0, qx = chosen[k][0] % W;
      if ((y0 - qy) * (y0 - qy) + (x0 - qx) * (x0 - qx) <= 12 * 12) { ok = false; break; }
    }
    if (ok) chosen.push(tried[i]);
    if (chosen.length >= nSrc) break;
  }

  // 先刻短的（支流），最后刻最长的（主河道）并加宽
  for (i = chosen.length - 1; i >= 1; i--) paintPath(water, chosen[i], 0);
  if (chosen.length) paintPath(water, chosen[0], 1);

  // 低洼处偶尔积成小湖
  for (i = 0; i < 3; i++) {
    var ly = 8 + rng.int(H - 16), lx = 8 + rng.int(W - 16);
    if (eLow[ly * W + lx] < percentile(eLow, 30)) stamp(water, ly, lx, 2);
  }
  return { water: water, chosen: chosen };
}

/* ---------------- 造世界 ---------------- */
function buildWorld(seed) {
  var rng = new RNG(seed);
  var e, y, x, i;

  // 高度场：大起伏 + 小起伏，四周偏低（水往外流）
  e = valueNoise(rng, 2, 3, 5);
  for (y = 0; y < H; y++) {
    var yy = -1 + 2 * y / (H - 1);
    for (x = 0; x < W; x++) {
      var xx = -1 + 2 * x / (W - 1);
      e[y * W + x] -= 0.20 * (yy * yy + xx * xx);
    }
  }
  e = norm(e);
  e = norm(smooth(e, 1));

  // 生态场：另一套噪声，决定森林/湿地
  var eco = norm(smooth(valueNoise(rng, 3, 4, 3), 2));

  // 坡度：高度梯度
  var gy = new Float32Array(N), gx = new Float32Array(N);
  for (y = 0; y < H; y++) {
    for (x = 0; x < W; x++) {
      i = y * W + x;
      var ym = y > 0 ? i - W : i, yp = y < H - 1 ? i + W : i;
      var xm = x > 0 ? i - 1 : i, xp = x < W - 1 ? i + 1 : i;
      gy[i] = (e[yp] - e[ym]) * 60 * ((y > 0 && y < H - 1) ? 0.5 : 1);
      gx[i] = (e[xp] - e[xm]) * 60 * ((x > 0 && x < W - 1) ? 0.5 : 1);
    }
  }
  var sl = new Float32Array(N);
  for (i = 0; i < N; i++) sl[i] = Math.sqrt(gx[i] * gx[i] + gy[i] * gy[i]);
  var slope = norm(sl);

  // 水：先填平坑，再从高处顺流而下
  var low = fillDepressions(e);
  var carved = carveRivers(low, rng, 5);
  var water = carved.water;

  var world = new Uint8Array(N);
  for (i = 0; i < N; i++) world[i] = LAND;

  // 山：高处成山
  var mtn = new Uint8Array(N);
  for (i = 0; i < N; i++) if (e[i] > 0.775 && !water[i]) { mtn[i] = 1; world[i] = MOUNTAIN; }

  // 林：湿处、坡陡处成林
  for (i = 0; i < N; i++) {
    if (water[i] || mtn[i]) continue;
    if ((e[i] > 0.52 && eco[i] > 0.45) || eco[i] > 0.72) world[i] = GREEN;
  }

  // 田：近水、平坦、不太湿的低地，且要成片（去掉碎田）
  var distW = distanceTo(water, 60);
  var farm = new Uint8Array(N);
  for (i = 0; i < N; i++) {
    if (!water[i] && world[i] !== MOUNTAIN && slope[i] < 0.55 && e[i] < 0.68 &&
        distW[i] < 14 && eco[i] < 0.66) farm[i] = 1;
  }
  for (var r = 0; r < 2; r++) {
    var nf = neighborsSum(farm);
    for (i = 0; i < N; i++) if (nf[i] < 5) farm[i] = 0;
  }
  for (i = 0; i < N; i++) if (farm[i]) world[i] = FARM;

  // 河最后盖上（水会切穿山和田）
  for (i = 0; i < N; i++) if (water[i]) world[i] = WATER;

  // 可建度：坡缓 + 近水 + 生态不敏感（distW 就是到河的距离，河已盖到 world 上）
  var fit = new Float32Array(N);
  for (i = 0; i < N; i++) {
    var wg = Math.exp(-distW[i] / 12.0);
    fit[i] = clamp(1.0 - 0.72 * slope[i] - 0.42 * eco[i] + 0.30 * wg, 0.08, 1.0);
  }

  // 选镇址：近水、平、开阔，且离边界远
  var openGround = new Uint8Array(N), near = new Uint8Array(N);
  for (y = 0; y < H; y++) {
    for (x = 0; x < W; x++) {
      i = y * W + x;
      if ((world[i] === LAND || world[i] === GREEN) && distW[i] < 15) openGround[i] = 1;
      if (world[i] === LAND && distW[i] < 10 && y >= 18 && y < H - 18 && x >= 18 && x < W - 18) near[i] = 1;
    }
  }
  var openBig = boxMean(openGround, 11);
  var fitNear = new Float32Array(N);
  for (i = 0; i < N; i++) fitNear[i] = fit[i] * near[i];
  var fitBig = boxMean(fitNear, 6);

  var bestScore = -1e9, cy = H >> 1, cx = W >> 1;
  for (i = 0; i < N; i++) {
    if (!near[i]) continue;
    var score = openBig[i] * (0.40 + 3.00 * fitBig[i]) + 0.15 * Math.exp(-distW[i] / 12.0);
    if (score > bestScore) { bestScore = score; cy = (i / W) | 0; cx = i % W; }
  }

  // 镇上先落 5×5 一小簇人家（只落在空地上）
  var hasRes = false;
  for (var dy = -2; dy <= 2; dy++) {
    for (var dx = -2; dx <= 2; dx++) {
      var py = cy + dy, px = cx + dx;
      if (py >= 0 && py < H && px >= 0 && px < W && world[py * W + px] === LAND) {
        world[py * W + px] = RES; hasRes = true;
      }
    }
  }
  if (!hasRes) { world[cy * W + cx] = RES; }

  var green0 = new Uint8Array(N);
  for (i = 0; i < N; i++) if (world[i] === GREEN) green0[i] = 1;

  return { world: world, fit: fit, green0: green0, rng: rng,
           fuel: new Int8Array(N), fireAge: new Int16Array(N),
           cy: cy, cx: cx, seed: seed };
}

/* ---------------- 灾害 ---------------- */
/* 地震：震中全塌，外圈按距离衰减；只毁房子、路、田 */
function quake(st, cy, cx, radius) {
  radius = radius || QUAKE_R;
  var w = st.world, rng = st.rng, hit = 0, y, x;
  for (y = 0; y < H; y++) {
    for (x = 0; x < W; x++) {
      var d = Math.sqrt((y - cy) * (y - cy) + (x - cx) * (x - cx));
      if (d > radius) continue;
      var solid = d <= radius * 0.55 || rng.next() < clamp(1.30 - d / radius, 0, 1);
      if (!solid) continue;
      var v = w[y * W + x];
      if (v === RES || v === COM || v === IND || v === ROAD || v === FARM) {
        w[y * W + x] = RUBBLE; hit++;
      }
    }
  }
  return hit;
}

/* 洪水：一圈圈往外漫，水不爬坡，越外越浅；房子路塌成废墟，林田冲成烂地 */
function flood(st, cy, cx, radius) {
  radius = radius || FLOOD_R;
  var w = st.world, fit = st.fit, rng = st.rng;
  var reach = new Uint8Array(N);
  reach[cy * W + cx] = 1;
  var ring = [cy * W + cx];
  var dirs = [[1, 0], [-1, 0], [0, 1], [0, -1]];
  for (var s = 0; s < radius; s++) {
    var nxt = [];
    for (var ri = 0; ri < ring.length; ri++) {
      var i = ring[ri], y = (i / W) | 0, x = i % W;
      for (var k = 0; k < 4; k++) {
        var ny = y + dirs[k][0], nx = x + dirs[k][1];
        if (ny < 0 || ny >= H || nx < 0 || nx >= W) continue;
        var j = ny * W + nx;
        if (reach[j]) continue;
        var dd = (ny - cy) * (ny - cy) + (nx - cx) * (nx - cx);
        if (dd > radius * radius) continue;
        if (fit[j] < fit[i] - FLOOD_DROP) continue;              // 坡地：水爬不上去
        if (rng.next() < FLOOD_THIN * Math.sqrt(dd) / radius) continue; // 越外越浅
        reach[j] = 1; nxt.push(j);
      }
    }
    ring = nxt;
    if (!ring.length) break;
  }
  var hit = 0;
  for (var q = 0; q < N; q++) {
    if (!reach[q]) continue;
    var v = w[q];
    if (v === FARM || v === GREEN) { w[q] = LAND; hit++; }
    else if (v === RES || v === COM || v === IND || v === ROAD) { w[q] = RUBBLE; hit++; }
  }
  return hit;
}

/* 点火：中心附近能烧的先着起来，之后每步自己往外烧一圈 */
function ignite(st, cy, cx) {
  var w = st.world, hit = 0, q;
  for (var y = Math.max(0, cy - 3); y <= Math.min(H - 1, cy + 3); y++) {
    for (var x = Math.max(0, cx - 3); x <= Math.min(W - 1, cx + 3); x++) {
      var d = Math.sqrt((y - cy) * (y - cy) + (x - cx) * (x - cx));
      if (d > 1.8) continue;
      q = y * W + x;
      var v = w[q];
      if (v === RES || v === COM || v === IND || v === FARM || v === GREEN) {
        st.fuel[q] = v; w[q] = ONFIRE; st.fireAge[q] = 0; hit++;
      }
    }
  }
  return hit;
}

/* 火烧一步：烧够时间的熄灭，同时往邻格蔓延。返回新点着的格数 */
function burnStep(st, sy, sx) {
  var w = st.world, rng = st.rng, i, q;
  var fire = new Uint8Array(N), anyFire = false;
  for (i = 0; i < N; i++) if (w[i] === ONFIRE) { fire[i] = 1; anyFire = true; }
  if (!anyFire) return 0;

  var nHot = neighborsSum(fire);
  var light = [];
  for (var y = 0; y < H; y++) {
    for (var x = 0; x < W; x++) {
      i = y * W + x;
      if (fire[i]) continue;
      if (nHot[i] === 0) continue;
      var v = w[i];
      if (!(v === RES || v === COM || v === IND || v === FARM || v === GREEN)) continue;  // 路和水烧不着
      var d = Math.sqrt((y - sy) * (y - sy) + (x - sx) * (x - sx));
      if (d > FIRE_R) continue;
      var p = 1 - Math.pow(1 - FIRE_SPREAD, nHot[i]);
      p *= clamp(1.25 - d / (FIRE_R + 1), 0.12, 1.0);
      if (rng.next() < p) light.push(i);
    }
  }

  // (a) 烧够时间的先熄灭：房子变废墟，林田变焦土
  for (i = 0; i < N; i++) {
    if (!fire[i]) continue;
    st.fireAge[i]++;
    if (st.fireAge[i] >= FIRE_LIFE) {
      var f = st.fuel[i];
      w[i] = (f === FARM || f === GREEN) ? LAND : RUBBLE;
      st.fireAge[i] = 0; st.fuel[i] = 0;
    }
  }
  // (b) 再把新点着的写上
  for (var k = 0; k < light.length; k++) {
    q = light[k];
    st.fuel[q] = w[q]; w[q] = ONFIRE; st.fireAge[q] = 0;
  }
  return light.length;
}

function strike(st, cy, cx, kind) {
  if (kind === 'flood') return flood(st, cy, cx);
  if (kind === 'fire') return ignite(st, cy, cx);
  return quake(st, cy, cx);
}

/* ---------------- 城市演化：一步 ---------------- */
function step(st) {
  var world = st.world, fit = st.fit, green0 = st.green0, rng = st.rng, i, y, x;

  var res = new Uint8Array(N), com = new Uint8Array(N), ind = new Uint8Array(N);
  var urb = new Uint8Array(N), road = new Uint8Array(N), isFarm = new Uint8Array(N);
  var dev = new Uint8Array(N);
  for (i = 0; i < N; i++) {
    var v = world[i];
    if (v === RES) { res[i] = 1; urb[i] = 1; }
    else if (v === COM) { com[i] = 1; urb[i] = 1; }
    else if (v === IND) { ind[i] = 1; urb[i] = 1; }
    else if (v === ROAD) road[i] = 1;
    else if (v === FARM) isFarm[i] = 1;
    if (v === LAND || v === GREEN || v === FARM) {
      // 最外两圈留空：城市不该长到"世界之外"，否则看起来像被地图边框切掉
      var iy = (i / W) | 0, ix = i % W;
      if (iy > 1 && iy < H - 2 && ix > 1 && ix < W - 2) dev[i] = 1;
    }
  }

  var nRes = neighborsSum(res), nCom = neighborsSum(com), nInd = neighborsSum(ind);
  var nUrb = neighborsSum(urb), nRoad = neighborsSum(road);

  // 拥挤度
  var dens = boxMean(urb, R_DENS);
  var crowd = new Float32Array(N);
  for (i = 0; i < N; i++) crowd[i] = clamp((dens[i] - CROWD_START) / (1 - CROWD_START), 0, 1);

  // 绿地账本
  var eaten = new Uint8Array(N), eatenSum = 0, greenTotal = 0;
  for (i = 0; i < N; i++) {
    if (green0[i] && urb[i]) { eaten[i] = 1; eatenSum++; }
    if (green0[i]) greenTotal++;
  }
  var gLocal = boxMean(eaten, R_DENS);
  var gTotal = eatenSum / Math.max(greenTotal, 1);
  var ecoBrake = 1 - GREEN_GLOBAL_BRAKE * clamp(
    (gTotal - GREEN_GLOBAL_START) / (1 - GREEN_GLOBAL_START), 0, 1);

  // 租金：越密、越靠中心越贵
  var sumY = 0, sumX = 0, cnt = 0;
  for (i = 0; i < N; i++) if (urb[i]) { sumY += (i / W) | 0; sumX += i % W; cnt++; }
  var ucy = cnt > 8 ? sumY / cnt : H / 2, ucx = cnt > 8 ? sumX / cnt : W / 2;
  var rent = new Float32Array(N), maxDim = 0.45 * Math.max(H, W);
  for (y = 0; y < H; y++) {
    for (x = 0; x < W; x++) {
      i = y * W + x;
      var d = Math.sqrt((y - ucy) * (y - ucy) + (x - ucx) * (x - ucx));
      var center = Math.pow(clamp(1 - d / maxDim, 0, 1), 1.4);
      rent[i] = 0.55 * dens[i] + 0.45 * center;
    }
  }

  // 可建度 + 邻居带动 + 拥挤抑制 + 生态刹车
  // 注意：这里用当次新抽的随机数判定"长不长"，另外单独抽一组 r1 判定"长成什么"。
  // 两者必须独立，否则能长出来的格子天然是"随机数极小"的那批，会全部被判成商业。
  var grow = new Uint8Array(N);
  for (i = 0; i < N; i++) {
    if (!dev[i]) continue;
    var drive = DRV_RES * nRes[i] + DRV_COM * nCom[i] + DRV_IND * nInd[i]
              + (nRoad[i] > 0 ? DRV_ROAD : 0);
    var p = drive * (0.45 + 0.75 * fit[i]) * (1 - CROWD_POWER * crowd[i]) * ecoBrake;
    if (isFarm[i]) p *= (nRoad[i] > 0 ? 0.45 : 0.13);   // 农田是软障碍：慢慢啃
    p = clamp(p, 0, P_CAP);
    if (rng.next() < p) grow[i] = 1;
  }

  // 用途分配用的独立随机数
  var r1 = new Float32Array(N);
  for (i = 0; i < N; i++) r1[i] = rng.next();

  // 绿地：吃掉越多，周围越难再吃
  for (i = 0; i < N; i++) {
    if (!grow[i]) continue;
    if (world[i] === GREEN && rng.next() <= clamp(GREEN_LOCAL * gLocal[i], 0, 0.80)) grow[i] = 0;
  }

  // 谁出得起租金：高→商业，低→工业，中间→住宅
  var isCom = new Uint8Array(N), isInd = new Uint8Array(N);
  for (i = 0; i < N; i++) {
    if (!grow[i]) continue;
    var pCom = clamp(0.02 + 2.60 * Math.pow(Math.max(rent[i] - 0.50, 0), 1.7)
                     + 0.07 * Math.min(nCom[i], 3) / 3, 0, 0.80);
    var pInd = clamp(0.42 - 0.65 * rent[i], 0.03, 0.45) * (0.55 + 1.20 * (1 - fit[i]));
    if (r1[i] < pCom) isCom[i] = 1;
    else if (r1[i] < pCom + pInd) isInd[i] = 1;
  }

  // ---- 修路 ----
  var roadCount = 0, urbCount = 0;
  for (i = 0; i < N; i++) { if (road[i]) roadCount++; if (urb[i]) urbCount++; }
  var sizeF = clamp((urbCount - ROAD_FIRST) / ROAD_FULL, 0, 1);
  var roadShare = roadCount / Math.max(urbCount, 1);
  var roadBrake = clamp(1 - (roadShare - 0.12) / 0.10, 0.06, 1.0);

  var newRoad = new Uint8Array(N);
  var r2 = new Float32Array(N);
  for (i = 0; i < N; i++) r2[i] = rng.next();

  var dirs4 = [[1, 0], [-1, 0], [0, 1], [0, -1]];

  if (urbCount >= ROAD_FIRST) {
    var rateArr = new Float32Array(N);
    for (i = 0; i < N; i++) {
      rateArr[i] = ROAD_BASE * (0.12 + 0.88 * sizeF) * (1 + 0.80 * dens[i]) * roadBrake;
    }

    // (a) 顺着已有路往前接 —— 开局没有路时整段跳过
    if (roadCount > 0) {
      var nearUrb = boxMean(urb, 3);
      for (y = 1; y < H - 1; y++) {
        for (x = 1; x < W - 1; x++) {
          i = y * W + x;
          if (nRoad[i] < 1) continue;

          // 顺着已有路延伸：身后是路，且身前也是路（补缺口）或身后连两格路（顺势延长）
          var lineOk = false;
          for (var k = 0; k < 4; k++) {
            var dy = dirs4[k][0], dx = dirs4[k][1];
            var by = y - dy, bx = x - dx;          // 身后
            var ay = y + dy, ax = x + dx;          // 身前
            var sy = y - 2 * dy, sx = x - 2 * dx;  // 身后两格
            if (by < 0 || by >= H || bx < 0 || bx >= W) continue;
            if (!road[by * W + bx]) continue;
            var aheadOk = (ay >= 0 && ay < H && ax >= 0 && ax < W && road[ay * W + ax]);
            var straightOk = (sy >= 0 && sy < H && sx >= 0 && sx < W && road[sy * W + sx]);
            if (aheadOk || straightOk) { lineOk = true; break; }
          }

          var rateI = rateArr[i];
          var pDev = lineOk ? rateI : rateI * ROAD_STUB;
          var okDev = dev[i] && (nearUrb[i] > 0.03 || nUrb[i] >= 1);
          var okUrb = urb[i] && nUrb[i] >= 2;
          if (okDev && !grow[i] && r2[i] < pDev) newRoad[i] = 1;
          else if (okUrb && lineOk && r2[i] < rateI * 0.06) newRoad[i] = 1;
        }
      }
    }

    // 还没有路的街区：打通一条新街，从街区里一直铺到空地为止
    var roadB7 = boxMean(road, 7);
    if (rng.next() < 0.05 * (0.35 + 0.65 * sizeF)) {
      var slots = [];
      for (i = 0; i < N; i++) if (urb[i] && nUrb[i] >= 7 && roadB7[i] < 0.004) slots.push(i);
      if (slots.length) {
        var pick0 = slots[rng.int(slots.length)];
        var y0 = (pick0 / W) | 0, x0 = pick0 % W, opts = [];
        for (var kk = 0; kk < 4; kk++) {
          var ddy = dirs4[kk][0], ddx = dirs4[kk][1], exitK = null, hits = 0;
          for (var s2 = 1; s2 <= 26; s2++) {
            var yy = y0 + ddy * s2, xx = x0 + ddx * s2;
            if (yy < 0 || yy >= H || xx < 0 || xx >= W) break;
            if (world[yy * W + xx] === WATER || world[yy * W + xx] === MOUNTAIN) break;
            if (road[yy * W + xx]) hits++;
            if (dev[yy * W + xx]) { exitK = s2; break; }
          }
          if (exitK !== null && exitK >= 4) opts.push([exitK, ddy, ddx, hits]);
        }
        if (opts.length) {
          var wsum = 0, k3;
          for (k3 = 0; k3 < opts.length; k3++) wsum += 1 + 3 * Math.min(opts[k3][3], 1);
          var rr = rng.next() * wsum, acc = 0, sel = opts[0];
          for (k3 = 0; k3 < opts.length; k3++) {
            acc += 1 + 3 * Math.min(opts[k3][3], 1);
            if (rr <= acc) { sel = opts[k3]; break; }
          }
          for (var k4 = 0; k4 <= sel[0]; k4++) {
            var py2 = y0 + sel[1] * k4, px2 = x0 + sel[2] * k4;
            if (py2 < 0 || py2 >= H || px2 < 0 || px2 >= W) break;
            var idx2 = py2 * W + px2;
            if (road[idx2] || newRoad[idx2]) continue;
            newRoad[idx2] = 1;
          }
        }
      }
    }
  }

  // 桥：路修到河边、对岸有地、附近已是城区
  var nDev = neighborsSum(dev);
  var bridge = new Uint8Array(N);
  for (i = 0; i < N; i++) {
    if (world[i] === WATER && nRoad[i] >= 1 && nUrb[i] >= 2 && nDev[i] >= 2 &&
        r2[i] < 0.035 * (0.25 + 0.75 * sizeF)) bridge[i] = 1;
  }

  // 落盘
  for (i = 0; i < N; i++) {
    if (grow[i]) world[i] = isCom[i] ? COM : (isInd[i] ? IND : RES);
    if (newRoad[i] || bridge[i]) world[i] = ROAD;
  }

  // 租金竞争：只有最贵的那一小块能挤走住宅
  var thr = 1.0;
  if (urbCount > 60) {
    var rents = [];
    for (i = 0; i < N; i++) if (urb[i]) rents.push(rent[i]);
    thr = percentile(rents, 88);
  }
  for (i = 0; i < N; i++) {
    if (res[i] && rent[i] >= thr && rng.next() < P_TAKEOVER) world[i] = COM;
  }

  // 灾后：废墟不会自己长回来，靠周边城区一点点清
  for (i = 0; i < N; i++) {
    if (world[i] !== RUBBLE) continue;
    var nearCity = (nUrb[i] + nRoad[i]) >= 2;
    if (rng.next() < (nearCity ? RUBBLE_CLEAR : RUBBLE_FADE)) world[i] = LAND;
  }

  if (typeof global !== 'undefined' && global.__SIMDBG) {
    global.__SIMDBG({ dens: dens, rent: rent, grow: grow, isCom: isCom, isInd: isInd });
  }
}

/* ---------------- 统计 ---------------- */
function stats(st) {
  var w = st.world, s = { res: 0, com: 0, ind: 0, road: 0, rubble: 0, water: 0,
                          farm: 0, green: 0, mountain: 0, land: 0, fire: 0, pop: 0 };
  for (var i = 0; i < N; i++) {
    switch (w[i]) {
      case RES: s.res++; break;
      case COM: s.com++; break;
      case IND: s.ind++; break;
      case ROAD: s.road++; break;
      case RUBBLE: s.rubble++; break;
      case WATER: s.water++; break;
      case FARM: s.farm++; break;
      case GREEN: s.green++; break;
      case MOUNTAIN: s.mountain++; break;
      case LAND: s.land++; break;
      case ONFIRE: s.fire++; break;
    }
  }
  s.pop = s.res * 55 + s.com * 40;
  s.urban = s.res + s.com + s.ind;
  return s;
}

/* 导出：浏览器里挂到 window.SIM，Node 里可 require 做测试 */
var SIM = {
  W: W, H: H, N: N,
  WATER: WATER, LAND: LAND, MOUNTAIN: MOUNTAIN, FARM: FARM, GREEN: GREEN,
  ROAD: ROAD, RES: RES, COM: COM, IND: IND, RUBBLE: RUBBLE, ONFIRE: ONFIRE,
  COLORS: COLORS, NAMES: NAMES, DIS_CN: DIS_CN, DIS_R: DIS_R,
  buildWorld: buildWorld, step: step, stats: stats,
  quake: quake, flood: flood, ignite: ignite, burnStep: burnStep, strike: strike,
  RNG: RNG
};

if (typeof module !== 'undefined' && module.exports) module.exports = SIM;
if (typeof window !== 'undefined') window.SIM = SIM;
