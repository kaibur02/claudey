// The copy of three.js given to the pages he builds, which cannot load anything from the internet.
import * as three from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

window.THREE = { ...three, OrbitControls };
