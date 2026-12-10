WIDTH = 41

row = [0] * WIDTH
row[WIDTH // 2] = 1

def next_row(old):
    new = [0] * WIDTH
    for i in range(WIDTH):
        left = old[(i - 1) % WIDTH]
        right = old[(i + 1) % WIDTH]
        new[i] = 1 if left != right else 0
    return new

print(''.join('#' if x else '.' for x in row))
for step in range(16):
    row = next_row(row)
    print(''.join('#' if x else '.' for x in row))
