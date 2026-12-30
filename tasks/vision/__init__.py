"""Deployable geometric RGB controllers for the three SO-101 bench tasks.

Everything in this package consumes only the deployable observation:
RGB images, joint state in course follower units and the task prompt.  No
object pose, contact or physics state is read from the simulator.
"""
