import unittest
from controls import PoseGate, SwipeGate, PinchGate, ScrollGate


class TestControls(unittest.TestCase):
    def test_pose_hold_and_release(self):
        gate = PoseGate()
        self.assertIsNone(gate.update("Victory", 0.0))
        self.assertIsNone(gate.update("Victory", 0.49))
        self.assertEqual(gate.update("Victory", 0.51), "Victory")
        self.assertIsNone(gate.update("Victory", 1.0))
        self.assertIsNone(gate.update(None, 1.1))
        self.assertIsNone(gate.update("Victory", 1.2))  # brief dropout
        self.assertIsNone(gate.update(None, 2.0))
        self.assertIsNone(gate.update(None, 2.4))
        self.assertIsNone(gate.update("Victory", 2.5))
        self.assertEqual(gate.update("Victory", 3.01), "Victory")

    def test_pinch_hysteresis_and_loss(self):
        gate = PinchGate()
        self.assertIsNone(gate.update(.19, 0, False))
        self.assertIsNone(gate.update(.19, .1, True))
        self.assertEqual(gate.update(.19, .23, True), "down")
        self.assertIsNone(gate.update(.35, .3, True))
        self.assertEqual(gate.update(.44, .4, True), "up")
        self.assertIsNone(gate.update(.2, .5, True))
        self.assertEqual(gate.update(.2, .65, True), "down")
        self.assertEqual(gate.update(None, .7, False), "up")

    def test_swipe(self):
        gate = SwipeGate()
        self.assertIsNone(gate.update((.2,.4), 0))
        self.assertEqual(gate.update((.41,.42), .4), "r")
        self.assertIsNone(gate.update((.7,.42), .5))
        gate.update(None, .6)
        gate.update(None, 1.0)
        self.assertIsNone(gate.update((.7,.7), 1.1))
        self.assertEqual(gate.update((.72,.46), 1.4), "u")

    def test_scroll(self):
        gate = ScrollGate()
        self.assertEqual(gate.update(.5), 0)
        self.assertEqual(gate.update(.44), 1)
        self.assertEqual(gate.update(None), 0)
        self.assertEqual(gate.update(.4), 0)
        self.assertEqual(gate.update(.47), -1)


if __name__ == "__main__":
    unittest.main()
