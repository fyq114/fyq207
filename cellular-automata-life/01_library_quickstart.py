import cellpylib as cpl

ca = cpl.init_simple(200)

ca = cpl.evolve(ca, timesteps=100, memoize=True,
                apply_rule=lambda n, c, t: cpl.nks_rule(n, 90))

cpl.plot(ca)
