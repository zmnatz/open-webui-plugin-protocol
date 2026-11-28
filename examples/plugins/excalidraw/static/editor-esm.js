// The editor module when the page loads Excalidraw from esm.sh: the page's import map resolves
// these names to esm.sh. It exports the same names as the self-hosted build (self-host/editor.js).
import * as React from "react";
import { createRoot } from "react-dom/client";
import { Excalidraw, MainMenu, convertToExcalidrawElements } from "@excalidraw/excalidraw";

export { React, createRoot, Excalidraw, MainMenu, convertToExcalidrawElements };
