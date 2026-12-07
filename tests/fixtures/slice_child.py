"""Run the first slice in a real process so it can be SIGKILLed between save and delivery."""
import sys

from worldd.clock import FakeClock
from worldd.world import World

world = World(sys.argv[1], FakeClock(), seed=int(sys.argv[2]))
for _ in range(7200):
    world.clock.advance(1)
    world.advance(1)
