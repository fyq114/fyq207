import matplotlib.pyplot as plt

WIDTH = 161
HEIGHT = 60

grid = [[0] * WIDTH for _ in range(HEIGHT)]
grid[0][WIDTH // 2] = 1

def next_row(old):
    new = [0] * WIDTH
    for i in range(WIDTH):
        left = old[(i - 1) % WIDTH]
        right = old[(i + 1) % WIDTH]
        new[i] = 1 if left != right else 0
    return new

plt.ion()
img = plt.imshow(grid, cmap='Greys', vmin=0, vmax=1, interpolation='none')
fig = img.figure

for t in range(1, HEIGHT):
    if not plt.fignum_exists(fig.number):
        break
    grid[t] = next_row(grid[t - 1])
    img.set_data(grid)
    plt.pause(0.05)

if plt.fignum_exists(fig.number):
    plt.ioff()
    plt.show()
