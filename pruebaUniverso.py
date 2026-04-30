import webview
import os
import json
import random
import http.server
import socketserver
import threading
import urllib.parse
import re

# =====================================================================
# SERVIDOR LOCAL DE STREAMING DE VIDEO (Soporta Range Requests)
# =====================================================================
class RangeRequestHandler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = urllib.parse.unquote(path)
        if os.name == 'nt' and path.startswith('/') and len(path) > 2 and path[2] == ':':
            return path[1:]
        return path

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Range')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()
        
    def do_GET(self):
        try:
            super().do_GET()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            pass

    def log_message(self, format, *args):
        pass

    def send_head(self):
        path = self.translate_path(self.path)
        f = None
        if os.path.isdir(path):
            self.send_error(403, "Directory listing not supported")
            return None
        try:
            f = open(path, 'rb')
        except OSError:
            self.send_error(404, "File not found")
            return None
        
        try:
            fs = os.fstat(f.fileno())
            file_len = fs[6]
            
            if "Range" in self.headers:
                range_match = re.search(r'bytes=(\d+)-(\d*)', self.headers["Range"])
                if range_match:
                    first_byte = int(range_match.group(1))
                    last_byte_str = range_match.group(2)
                    last_byte = int(last_byte_str) if last_byte_str else file_len - 1
                    
                    length = last_byte - first_byte + 1
                    self.send_response(206)
                    self.send_header("Content-Type", self.guess_type(path))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {first_byte}-{last_byte}/{file_len}")
                    self.send_header("Content-Length", str(length))
                    self.end_headers()
                    f.seek(first_byte)
                    return f
            
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Length", str(file_len))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            return f
        except Exception as e:
            f.close()
            raise e

    def copyfile(self, source, outputfile):
        try:
            if "Range" in self.headers:
                range_match = re.search(r'bytes=(\d+)-(\d*)', self.headers["Range"])
                if range_match:
                    first_byte = int(range_match.group(1))
                    last_byte_str = range_match.group(2)
                    if last_byte_str:
                        last_byte = int(last_byte_str)
                    else:
                        fs = os.fstat(source.fileno())
                        last_byte = fs[6] - 1
                    length = last_byte - first_byte + 1
                    
                    remaining = length
                    while remaining > 0:
                        chunk = source.read(min(remaining, 65536))
                        if not chunk: break
                        outputfile.write(chunk)
                        remaining -= len(chunk)
                    return
            super().copyfile(source, outputfile)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            pass

def start_local_server():
    handler = RangeRequestHandler
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever)
    t.daemon = True
    t.start()
    return port

# =====================================================================
# 1. EL BACKEND (LÓGICA DE PYTHON Y PERSISTENCIA NATIVA)
# =====================================================================
class BackendAPI:
    def __init__(self):
        self.server_port = start_local_server()
        self.db_file = "biblioteca_orbital.json"
        
        # Colores en Hexadecimal para Three.js y Tailwind para UI
        self.colors_hex = [0xa8c7fa, 0x7fcfff, 0x6dd58c, 0xf2b8b5, 0xd3e3fd, 0xc4c7c5]
        self.colors = ["bg-[#a8c7fa]", "bg-[#7fcfff]", "bg-[#6dd58c]", "bg-[#f2b8b5]", "bg-[#d3e3fd]", "bg-[#c4c7c5]"]
        
        self.db = self._cargar_db()
        self.current_data = {"ruta": "Ninguna", "archivos": []}
        self.active_id = None

    def _cargar_db(self):
        if os.path.exists(self.db_file):
            try:
                with open(self.db_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except: pass
        return {"metadata": {}}

    def _guardar_db(self):
        with open(self.db_file, 'w', encoding='utf-8') as f:
            json.dump(self.db, f, indent=4, ensure_ascii=False)

    def obtener_datos(self):
        return {"datos": self.current_data, "active_id": self.active_id}

    def seleccionar_carpeta(self):
        window = webview.windows[1] 
        result = window.create_file_dialog(webview.FileDialog.FOLDER)
        if not result: return
        
        self.current_data = self._escanear_directorio(result[0])
        self.active_id = None
        self._broadcast_js("recargarDatos()")

    def _escanear_directorio(self, raiz):
        ext_validas = ('.mp4', '.mkv', '.webm', '.ogg')
        archivos_encontrados = []
        _id = 1
        raiz = os.path.abspath(raiz)
        
        for dirpath, _, filenames in os.walk(raiz):
            rel_path = os.path.relpath(dirpath, raiz)
            nivel_calculado = 1 if rel_path == '.' else len(rel_path.split(os.sep)) + 1
            carpeta_nombre = "Raíz" if rel_path == '.' else os.path.basename(dirpath)
                
            for file in filenames:
                if file.lower().endswith(ext_validas):
                    ruta_completa = os.path.join(dirpath, file).replace('\\', '/')
                    url_stream = f"http://127.0.0.1:{self.server_port}/{ruta_completa}"
                    
                    meta = self.db["metadata"].get(ruta_completa, {})
                    titulo = meta.get("titulo", file)
                    desc = meta.get("desc", "")
                    nivel = meta.get("nivel", nivel_calculado)
                    
                    nivel_seguro = max(1, min(nivel, 5))
                    color_idx = (nivel_seguro - 1) % len(self.colors)
                    
                    archivos_encontrados.append({
                        "id": _id,
                        "nombre": titulo,
                        "archivo_original": file,
                        "descripcion": desc,
                        "nivel": nivel_seguro,
                        "carpeta": carpeta_nombre,
                        "color": self.colors[color_idx],
                        "color_hex": self.colors_hex[color_idx],
                        "ruta": ruta_completa,
                        "url_stream": url_stream
                    })
                    _id += 1

        return {"ruta": raiz, "archivos": archivos_encontrados}

    def actualizar_metadata(self, file_id, titulo, desc, nivel):
        archivo = next((f for f in self.current_data["archivos"] if f["id"] == file_id), None)
        if archivo:
            archivo["nombre"] = titulo
            archivo["descripcion"] = desc
            archivo["nivel"] = nivel
            
            nivel_seguro = max(1, min(nivel, 5))
            color_idx = (nivel_seguro - 1) % len(self.colors)
            archivo["color"] = self.colors[color_idx]
            archivo["color_hex"] = self.colors_hex[color_idx]

            self.db["metadata"][archivo["ruta"]] = {
                "titulo": titulo, "desc": desc, "nivel": nivel
            }
            self._guardar_db()
            self._broadcast_js("recargarDatos()")

    def exportar_json(self):
        window = webview.windows[1]
        result = window.create_file_dialog(webview.FileDialog.SAVE, save_filename='biblioteca_orbital.json')
        if result:
            with open(result[0], 'w', encoding='utf-8') as f:
                json.dump(self.db, f, indent=4, ensure_ascii=False)
            return True
        return False

    def importar_json(self):
        window = webview.windows[1]
        result = window.create_file_dialog(webview.FileDialog.OPEN, file_types=('Archivos JSON (*.json)',))
        if result:
            try:
                with open(result[0], 'r', encoding='utf-8') as f:
                    nueva_db = json.load(f)
                    if "metadata" in nueva_db:
                        self.db = nueva_db
                        self._guardar_db()
                        if self.current_data["ruta"] != "Ninguna":
                            self.current_data = self._escanear_directorio(self.current_data["ruta"])
                        self._broadcast_js("recargarDatos()")
                        return True
            except: pass
        return False

    def set_active_and_play(self, file_id):
        self.active_id = file_id
        self._broadcast_js(f"setActiveAndPlay({file_id})")

    def play_folder(self, folder_name):
        val = "null" if folder_name is None else f"'{folder_name}'"
        self._broadcast_js(f"setFolderFilter({val})")

    def _broadcast_js(self, js_code):
        for window in webview.windows:
            window.evaluate_js(js_code)


# =====================================================================
# 2. FRONTEND: VENTANA PRINCIPAL (THREE.JS + REPRODUCTOR)
# =====================================================================
HTML_UNIVERSO = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Universo Orbital 3D</title>
    
    <script src="https://cdn.tailwindcss.com"></script>
    <script>
        tailwind.config = { 
            theme: { extend: { colors: { 
                surface: '#131314', 'surface-container': '#1e1f20', 'surface-container-high': '#282a2c',
                onSurface: '#e3e3e3', onSurfaceVariant: '#c4c7c5', outlineVariant: '#444746',
                brand: '#a8c7fa', onBrand: '#062e6f',
            }}} 
        }
    </script>
    
    <!-- Three.js y OrbitControls -->
    <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>

    <style>
        @import url('https://fonts.googleapis.com/css2?family=Google+Sans:wght@400;500;700&display=swap');
        body { margin: 0; overflow: hidden; background-color: #020204; font-family: "Google Sans", sans-serif; }
        
        #three-canvas-container { position: absolute; inset: 0; z-index: 0; }
        
        .player-controls-overlay { opacity: 0; transition: opacity 0.3s ease; }
        #el-sol:hover .player-controls-overlay { opacity: 1; }
        
        .sb-scroll::-webkit-scrollbar { width: 6px; }
        .sb-scroll::-webkit-scrollbar-thumb { background: #444746; border-radius: 4px; }
    </style>
</head>
<body class="text-onSurface h-screen w-screen flex flex-col font-sans box-border bg-[#020204]">
    
    <!-- Contenedor WebGL Three.js (Fondo) -->
    <div id="three-canvas-container"></div>

    <!-- UI Overlay (Encima del 3D) -->
    <div class="absolute inset-0 pointer-events-none z-10 flex flex-col">
        
        <!-- Botón Abrir Sidebar -->
        <button id="btn-open-sidebar" onclick="toggleSidebar()" class="absolute top-4 left-4 z-[45] bg-surface-container hover:bg-surface-container-high p-2 rounded-full text-onSurface border border-outlineVariant transition-all shadow-md pointer-events-auto">
            <svg class="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h7" /></svg>
        </button>

        <!-- Sidebar Integrado -->
        <div id="universo-sidebar" class="absolute left-0 top-0 bottom-0 w-80 bg-surface-container border-r border-outlineVariant transform -translate-x-full transition-transform duration-300 z-[60] flex flex-col shadow-2xl pointer-events-auto">
            <div class="p-5 border-b border-outlineVariant flex justify-between items-center">
                <h2 class="font-medium text-onSurface tracking-wide text-sm">Biblioteca</h2>
                <button onclick="toggleSidebar()" class="text-onSurfaceVariant hover:text-onSurface p-1 rounded-md hover:bg-surface-container-high transition-colors">
                    <svg class="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" /></svg>
                </button>
            </div>
            <div id="sidebar-lista-videos" class="flex-1 overflow-y-auto sb-scroll p-4"></div>
        </div>

        <!-- EL SOL (REPRODUCTOR CENTRAL FIJO) -->
        <div id="el-sol" class="absolute top-1/2 left-1/2 transform -translate-x-1/2 -translate-y-1/2 w-32 aspect-square rounded-full border-[2px] border-outlineVariant bg-surface-container-high shadow-lg flex items-center justify-center z-40 transition-all duration-700 ease-in-out overflow-hidden pointer-events-auto">
            
            <div id="sol-placeholder" class="absolute inset-0 flex items-center justify-center group cursor-pointer" onclick="if(playlistActual.length > 0) reproducirSiguiente();">
                <div class="relative flex items-center justify-center w-12 h-12 bg-brand rounded-full transform group-hover:scale-105 transition-transform duration-300 shadow-[0_0_20px_rgba(168,199,250,0.5)]">
                    <svg class="w-6 h-6 text-onBrand ml-1" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z" /></svg>
                </div>
            </div>

            <!-- Reproductor -->
            <video id="main-player" class="hidden w-full h-full object-contain bg-black" controls controlsList="nodownload"></video>

            <!-- CAPA DE CONTROLES (90% Transparente Top-Left) -->
            <div id="player-overlay" class="hidden absolute inset-0 z-50 pointer-events-none player-controls-overlay">
                <div class="absolute top-3 left-3 flex flex-col gap-2 pointer-events-auto max-w-[80%]">
                    
                    <div class="flex items-center gap-2 bg-black/10 backdrop-blur-md p-1.5 rounded-xl border border-white/5 shadow-md">
                        <button onclick="cerrarReproductor()" class="bg-rose-600/80 hover:bg-rose-500 text-white px-2 py-1.5 rounded-lg text-[10px] font-bold transition-colors">✖ Cerrar</button>
                        <div class="w-px h-5 bg-white/20 mx-1"></div>
                        
                        <button onclick="reproducirAnterior()" class="w-8 h-8 rounded-full hover:bg-white/20 flex items-center justify-center text-white transition-colors">
                            <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7" /></svg>
                        </button>
                        <button onclick="togglePlayPause()" class="w-9 h-9 rounded-full bg-brand/80 hover:bg-brand flex items-center justify-center text-onBrand transition-transform active:scale-95 shadow-[0_0_10px_rgba(168,199,250,0.5)]">
                            <svg class="w-4 h-4 ml-0.5" fill="currentColor" viewBox="0 0 20 20"><path d="M4 4l12 6-12 6z"/></svg>
                        </button>
                        <button onclick="reproducirSiguiente()" class="w-8 h-8 rounded-full hover:bg-white/20 flex items-center justify-center text-white transition-colors">
                            <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" /></svg>
                        </button>
                        <div class="w-px h-5 bg-white/20 mx-1"></div>
                        
                        <button id="btn-shuffle" onclick="toggleShuffle()" class="w-8 h-8 rounded-full flex items-center justify-center text-onSurfaceVariant hover:text-white hover:bg-white/10 transition-colors" title="Aleatorio">
                            <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M16 3h5v5M4 20L21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/></svg>
                        </button>
                        <div class="w-px h-5 bg-white/20 mx-1"></div>

                        <div class="flex items-center gap-1">
                            <button id="btn-lvl-all" class="w-6 h-6 rounded-md font-bold text-[8px] text-brand bg-brand/20 transition-all" onclick="toggleNivel('all')">ALL</button>
                            <button id="btn-lvl-1" class="w-6 h-6 rounded-md font-bold text-[9px] text-[#a8c7fa] bg-surface-container transition-all opacity-40 hover:opacity-100" onclick="toggleNivel(1)">1</button>
                            <button id="btn-lvl-2" class="w-6 h-6 rounded-md font-bold text-[9px] text-[#7fcfff] bg-surface-container transition-all opacity-40 hover:opacity-100" onclick="toggleNivel(2)">2</button>
                            <button id="btn-lvl-3" class="w-6 h-6 rounded-md font-bold text-[9px] text-[#6dd58c] bg-surface-container transition-all opacity-40 hover:opacity-100" onclick="toggleNivel(3)">3</button>
                            <button id="btn-lvl-4" class="w-6 h-6 rounded-md font-bold text-[9px] text-[#f2b8b5] bg-surface-container transition-all opacity-40 hover:opacity-100" onclick="toggleNivel(4)">4</button>
                            <button id="btn-lvl-5" class="w-6 h-6 rounded-md font-bold text-[9px] text-[#d3e3fd] bg-surface-container transition-all opacity-40 hover:opacity-100" onclick="toggleNivel(5)">5</button>
                        </div>
                    </div>

                    <div class="flex items-center gap-2">
                        <div id="play-counter" class="bg-black/10 backdrop-blur-sm border border-white/5 px-2 py-1 rounded text-[10px] text-brand font-bold">0/0</div>
                        <div id="video-title" class="bg-black/10 backdrop-blur-sm border border-white/5 px-3 py-1 rounded text-xs text-white font-medium truncate max-w-sm drop-shadow-md"></div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <!-- Scripts de Interfaz y Datos -->
    <script>
        let currentFiles = [];
        let activeFileId = null;
        let folderFiltro = null;
        let playlistActual = [];
        let playlistIndex = -1;
        let isShuffle = false;
        let historialShuffle = [];
        let indiceHistorial = -1;
        let nivelesFiltro = new Set();
        
        const player = document.getElementById('main-player');
        player.onended = () => reproducirSiguiente();

        window.addEventListener('pywebviewready', recargarDatos);

        function recargarDatos() {
            window.pywebview.api.obtener_datos().then(res => {
                currentFiles = res.datos.archivos;
                activeFileId = res.active_id;
                construirPlaylist();
                renderOrbitasThreeJS();
                renderSidebarFolders();
            });
        }

        // ... Lógica de Sidebar y Reproductor (Se mantiene intacta) ...
        function toggleSidebar() {
            const sb = document.getElementById('universo-sidebar');
            if(sb.classList.contains('-translate-x-full')) sb.classList.remove('-translate-x-full');
            else sb.classList.add('-translate-x-full');
        }

        function setFolderFilter(folder) {
            folderFiltro = folder;
            construirPlaylist();
            if (playlistActual.length > 0) {
                if (isShuffle) { barajarAleatorio(); window.pywebview.api.set_active_and_play(historialShuffle[0]); } 
                else { window.pywebview.api.set_active_and_play(playlistActual[0].id); }
            } else { cerrarReproductor(); }
            renderSidebarFolders(); 
        }

        function setActiveAndPlay(id) {
            activeFileId = id;
            construirPlaylist();
            const archivo = currentFiles.find(f => f.id === id);
            if(archivo) {
                if(isShuffle) {
                    if(!historialShuffle.includes(id)) barajarAleatorio();
                    historialShuffle = historialShuffle.filter(x => x !== id);
                    historialShuffle.unshift(id);
                    indiceHistorial = 0;
                } else { playlistIndex = playlistActual.findIndex(x => x.id === id); }
                renderOrbitasThreeJS(); renderSidebarFolders(); lanzarVideoEnElSol(archivo);
            }
        }

        function lanzarVideoEnElSol(archivo) {
            const sol = document.getElementById('el-sol');
            sol.classList.remove('w-32', 'aspect-square', 'rounded-full', 'border-[2px]');
            sol.classList.add('w-[90%]', 'max-w-6xl', 'aspect-video', 'rounded-xl', 'border-0');
            
            document.getElementById('sol-placeholder').classList.add('hidden');
            player.classList.remove('hidden');
            document.getElementById('player-overlay').classList.remove('hidden');
            document.getElementById('btn-open-sidebar').classList.add('hidden'); 
            document.getElementById('universo-sidebar').classList.add('-translate-x-full'); 

            player.src = archivo.url_stream;
            player.play().catch(e => console.log("Autoplay requiere interacción inicial"));
            actualizarUI();
        }

        function cerrarReproductor() {
            player.pause(); activeFileId = null;
            const sol = document.getElementById('el-sol');
            sol.classList.add('w-32', 'aspect-square', 'rounded-full', 'border-[2px]');
            sol.classList.remove('w-[90%]', 'max-w-6xl', 'aspect-video', 'rounded-xl', 'border-0');
            
            document.getElementById('sol-placeholder').classList.remove('hidden');
            player.classList.add('hidden');
            document.getElementById('player-overlay').classList.add('hidden');
            document.getElementById('btn-open-sidebar').classList.remove('hidden');
            renderOrbitasThreeJS(); renderSidebarFolders();
        }

        function construirPlaylist() {
            let fuente = currentFiles;
            if (folderFiltro) fuente = fuente.filter(v => v.carpeta === folderFiltro);
            if (nivelesFiltro.size > 0) playlistActual = fuente.filter(v => nivelesFiltro.has(v.nivel)); else playlistActual = fuente;
            if(activeFileId) playlistIndex = playlistActual.findIndex(v => v.id === activeFileId); else playlistIndex = -1;
            actualizarUI();
        }

        function barajarAleatorio() {
            let ids = playlistActual.map(v => v.id);
            for (let i = ids.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [ids[i], ids[j]] = [ids[j], ids[i]]; }
            historialShuffle = ids; indiceHistorial = 0;
        }

        function toggleShuffle() {
            isShuffle = !isShuffle; const btn = document.getElementById('btn-shuffle');
            if (isShuffle) {
                barajarAleatorio();
                if (activeFileId) { historialShuffle = historialShuffle.filter(id => id !== activeFileId); historialShuffle.unshift(activeFileId); }
                btn.classList.add('text-brand', 'bg-brand/10'); btn.classList.remove('text-onSurfaceVariant');
            } else {
                historialShuffle = []; indiceHistorial = -1;
                btn.classList.remove('text-brand', 'bg-brand/10'); btn.classList.add('text-onSurfaceVariant');
            }
            actualizarUI();
        }

        function reproducirSiguiente() {
            if (playlistActual.length === 0) return;
            if (isShuffle) {
                if (indiceHistorial >= historialShuffle.length - 1 || historialShuffle.length === 0) barajarAleatorio(); else indiceHistorial++;
                setActiveAndPlay(historialShuffle[indiceHistorial]);
            } else {
                if (playlistIndex < playlistActual.length - 1) { playlistIndex++; setActiveAndPlay(playlistActual[playlistIndex].id); }
            }
        }

        function reproducirAnterior() {
            if (playlistActual.length === 0) return;
            if (isShuffle) {
                if (indiceHistorial > 0) { indiceHistorial--; setActiveAndPlay(historialShuffle[indiceHistorial]); }
            } else {
                if (playlistIndex > 0) { playlistIndex--; setActiveAndPlay(playlistActual[playlistIndex].id); }
            }
        }

        function togglePlayPause() { if(player.paused) player.play(); else player.pause(); }

        function toggleNivel(nivel) {
            if (nivel === 'all') nivelesFiltro.clear();
            else {
                if (nivelesFiltro.has(nivel)) nivelesFiltro.delete(nivel); else nivelesFiltro.add(nivel);
                if (nivelesFiltro.size === 5) nivelesFiltro.clear();
            }
            const btnAll = document.getElementById('btn-lvl-all');
            if (nivelesFiltro.size === 0) { btnAll.classList.replace('bg-surface-container', 'bg-brand'); btnAll.classList.replace('text-onSurface', 'text-onBrand'); } 
            else { btnAll.classList.replace('bg-brand', 'bg-surface-container'); btnAll.classList.replace('text-onBrand', 'text-onSurface'); }

            for(let i=1; i<=5; i++) {
                const btn = document.getElementById(`btn-lvl-${i}`);
                if(nivelesFiltro.size === 0 || nivelesFiltro.has(i)) { btn.classList.remove('opacity-40'); btn.classList.add('opacity-100'); } 
                else { btn.classList.add('opacity-40'); btn.classList.remove('opacity-100'); }
            }
            construirPlaylist(); if(isShuffle) barajarAleatorio(); renderOrbitasThreeJS();
        }

        function actualizarUI() {
            const contador = document.getElementById('play-counter');
            const title = document.getElementById('video-title');
            if(activeFileId) { const vid = playlistActual.find(v => v.id === activeFileId); if(vid) title.textContent = vid.nombre; }
            if (playlistActual.length === 0) { contador.textContent = '0/0'; return; }
            let displayIndex = 0;
            if (isShuffle) displayIndex = (indiceHistorial >= 0 && activeFileId) ? (indiceHistorial + 1) : 0;
            else displayIndex = playlistIndex >= 0 ? (playlistIndex + 1) : 0;
            contador.textContent = `${displayIndex} / ${playlistActual.length}`;
        }

        function toggleFolder(id) {
            const el = document.getElementById(id);
            const arrow = document.getElementById('arrow-' + id);
            if (el.style.display === 'none') { el.style.display = 'block'; if(arrow) arrow.style.transform = 'rotate(0deg)'; } 
            else { el.style.display = 'none'; if(arrow) arrow.style.transform = 'rotate(-90deg)'; }
        }

        function renderSidebarFolders() {
            const lista = document.getElementById('sidebar-lista-videos');
            if (currentFiles.length === 0) { lista.innerHTML = '<div class="text-center text-xs text-onSurfaceVariant mt-10">Sin archivos cargados</div>'; return; }

            const carpetas = {};
            currentFiles.forEach(f => { if (!carpetas[f.carpeta]) carpetas[f.carpeta] = []; carpetas[f.carpeta].push(f); });

            let html = `
            <div class="mb-2">
                <div class="flex items-center gap-2 mb-3 px-2 border-b border-outlineVariant pb-2 cursor-pointer group" onclick="toggleFolder('sb-folder-general')">
                    <svg id="arrow-sb-folder-general" class="w-4 h-4 text-onSurfaceVariant group-hover:text-onSurface transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.5 8.25l-7.5 7.5-7.5-7.5" /></svg>
                    <span class="text-lg">🪐</span><h2 class="text-xs font-medium text-onSurface flex-1">General</h2>
                    <button onclick="event.stopPropagation(); window.pywebview.api.play_folder(null)" class="text-brand hover:text-brand-hover p-1 rounded transition-all ${folderFiltro === null ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'}" title="Reproducir Todo">▶</button>
                </div>
                <div id="sb-folder-general" style="display: block;">`;

            for (const [nombreCarpeta, archivos] of Object.entries(carpetas)) {
                const safeId = 'sb-folder-' + nombreCarpeta.replace(/[^a-zA-Z0-9]/g, '') + Math.random().toString(36).substr(2, 5);
                const isFolderActive = folderFiltro === nombreCarpeta;
                html += `
                <div class="mb-4 pl-4 border-l border-outlineVariant ml-3">
                    <div class="flex items-center gap-2 mb-2 px-1 cursor-pointer group" onclick="toggleFolder('${safeId}')">
                        <svg id="arrow-${safeId}" class="w-3 h-3 text-onSurfaceVariant group-hover:text-onSurface transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.5 8.25l-7.5 7.5-7.5-7.5" /></svg>
                        <span class="text-xs">📁</span><h3 class="text-xs font-medium ${isFolderActive ? 'text-brand' : 'text-onSurfaceVariant'} flex-1 group-hover:text-onSurface transition-colors">${nombreCarpeta}</h3>
                        <button onclick="event.stopPropagation(); window.pywebview.api.play_folder('${nombreCarpeta}')" class="text-brand hover:text-brand-hover p-1 rounded transition-all ${isFolderActive ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'}" title="Reproducir Carpeta">▶</button>
                    </div>
                    <div id="${safeId}" style="display: block;" class="pl-2">`;

                archivos.forEach(f => {
                    const isActivo = f.id === activeFileId;
                    html += `
                    <div class="flex flex-col p-2.5 mb-1.5 rounded-lg transition-colors cursor-pointer ${isActivo ? 'bg-[#1f3760] border border-brand' : 'bg-surface-container hover:bg-surface-container-high border border-transparent'}" onclick="window.pywebview.api.set_active_and_play(${f.id})">
                        <div class="flex items-center gap-2 overflow-hidden">
                            <div class="w-2 h-2 rounded-full shrink-0 ${f.color}"></div>
                            <span class="truncate text-[11px] ${isActivo ? 'text-brand font-medium' : 'text-onSurface'}" title="${f.nombre}">${f.nombre}</span>
                        </div>
                    </div>`;
                });
                html += `</div></div>`;
            }
            html += `</div></div>`; 
            document.getElementById('sidebar-lista-videos').innerHTML = html;
        }

        // Prevenir eventos de UI en el lienzo 3D
        document.querySelectorAll('#el-sol, #universo-sidebar, #btn-open-sidebar').forEach(el => {
            el.addEventListener('mousedown', e => e.stopPropagation());
            el.addEventListener('wheel', e => e.stopPropagation());
        });
    </script>

    <!-- MOTOR 3D: THREE.JS -->
    <script>
        CanvasRenderingContext2D.prototype.roundRect = CanvasRenderingContext2D.prototype.roundRect || function (x, y, w, h, r) {
            if (w < 2 * r) r = w / 2; if (h < 2 * r) r = h / 2;
            this.beginPath(); this.moveTo(x + r, y); this.arcTo(x + w, y, x + w, y + h, r);
            this.arcTo(x + w, y + h, x, y + h, r); this.arcTo(x, y + h, x, y, r); this.arcTo(x, y, x + w, y, r); this.closePath();
            return this;
        }

        let scene, camera, renderer, controls, planetsGroup, starsObj;
        let threePlanets = [];
        let raycaster, mouse;

        function initThreeJS() {
            const container = document.getElementById('three-canvas-container');
            scene = new THREE.Scene();
            camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.1, 1000);
            camera.position.set(0, 35, 75); // Vista isométrica inicial

            renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
            renderer.setSize(window.innerWidth, window.innerHeight);
            renderer.setPixelRatio(window.devicePixelRatio);
            container.appendChild(renderer.domElement);

            controls = new THREE.OrbitControls(camera, renderer.domElement);
            controls.enableDamping = true;
            controls.dampingFactor = 0.05;
            controls.enablePan = false; // Mantiene el Sol en el centro

            scene.add(new THREE.AmbientLight(0xffffff, 0.3));
            const pointLight = new THREE.PointLight(0xa8c7fa, 2, 200);
            scene.add(pointLight);

            // Polvo Estelar (Fondo Cosmos)
            const gridCount = 3000;
            const gridGeom = new THREE.BufferGeometry();
            const gridPos = new Float32Array(gridCount * 3);
            for (let i = 0; i < gridCount; i++) {
                gridPos[i * 3] = (Math.random() - 0.5) * 300;
                gridPos[i * 3 + 1] = (Math.random() - 0.5) * 300;
                gridPos[i * 3 + 2] = (Math.random() - 0.5) * 300;
            }
            gridGeom.setAttribute('position', new THREE.BufferAttribute(gridPos, 3));
            starsObj = new THREE.Points(gridGeom, new THREE.PointsMaterial({ color: 0x8e918f, size: 0.15, transparent: true, opacity: 0.5 }));
            scene.add(starsObj);

            planetsGroup = new THREE.Group();
            scene.add(planetsGroup);

            raycaster = new THREE.Raycaster();
            mouse = new THREE.Vector2();

            renderer.domElement.addEventListener('click', onMouseClick3D, false);
            window.addEventListener('resize', () => {
                camera.aspect = window.innerWidth / window.innerHeight;
                camera.updateProjectionMatrix();
                renderer.setSize(window.innerWidth, window.innerHeight);
            });

            animate3D();
        }

        function createPlanetLabel(text, isActive) {
            const canvas = document.createElement('canvas');
            canvas.width = 512; canvas.height = 128;
            const ctx = canvas.getContext('2d');
            
            ctx.font = 'bold 36px "Google Sans", sans-serif';
            const textWidth = ctx.measureText(text).width;
            const padding = 40; const rectWidth = Math.min(textWidth + padding * 2, 512);
            const rectHeight = 64; const x = (512 - rectWidth) / 2; const y = 32;

            ctx.roundRect(x, y, rectWidth, rectHeight, 16);
            if (isActive) {
                ctx.fillStyle = '#e3e3e3'; ctx.fill(); ctx.fillStyle = '#062e6f';
            } else {
                ctx.fillStyle = 'rgba(30, 31, 32, 0.7)'; ctx.fill();
                ctx.lineWidth = 4; ctx.strokeStyle = '#444746'; ctx.stroke();
                ctx.fillStyle = '#e3e3e3';
            }
            
            ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
            ctx.fillText(textWidth > 430 ? text.substring(0, 22) + '...' : text, 256, y + rectHeight / 2 + 2);
            
            const tex = new THREE.CanvasTexture(canvas);
            const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true }));
            sprite.scale.set(10, 2.5, 1);
            return sprite;
        }

        function renderOrbitasThreeJS() {
            if(!planetsGroup) return;
            while(planetsGroup.children.length > 0){ planetsGroup.remove(planetsGroup.children[0]); }
            threePlanets = [];

            if(playlistActual.length === 0) return;

            const niveles = [...new Set(playlistActual.map(a => a.nivel))].sort((a,b) => a-b);
            const max = Math.max(niveles.length, 1);
            const isBigPlayer = activeFileId !== null;

            niveles.forEach((nivel, index) => {
                const safeNivel = Math.min(Math.max(nivel, 1), 5);
                const invertedIndex = 5 - safeNivel; // Nivel 5 = 0 (cerca), Nivel 1 = 4 (lejos)

                // Si el reproductor esta grande, empujamos las orbitas hacia afuera para que se vean
                const baseRadius = isBigPlayer ? 25 : 10;
                const rx = baseRadius + invertedIndex * 10;
                const ry = baseRadius + invertedIndex * 8;
                const speed = 0.15 + (invertedIndex * 0.05);

                // Línea de Órbita
                const curve = new THREE.EllipseCurve(0, 0, rx, ry, 0, 2 * Math.PI, false, 0);
                const points = curve.getPoints(100);
                const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineDashedMaterial({ color: 0x444746, dashSize: 0.5, gapSize: 0.5, transparent: true, opacity: isBigPlayer ? 0.2 : 0.6 }));
                line.computeLineDistances(); line.rotation.x = Math.PI / 2;
                planetsGroup.add(line);

                const archivosEnNivel = playlistActual.filter(a => a.nivel === nivel);
                archivosEnNivel.forEach((archivo, i) => {
                    const anguloBase = (2 * Math.PI / archivosEnNivel.length) * i;
                    const anguloFinal = anguloBase + (Math.random() * 0.2); 
                    const esActivo = archivo.id === activeFileId;

                    // Esfera 3D
                    const radius = esActivo ? 1.5 : 0.8;
                    const sphereMat = new THREE.MeshStandardMaterial({ 
                        color: archivo.color_hex, emissive: archivo.color_hex, 
                        emissiveIntensity: esActivo ? 0.6 : 0.2, roughness: 0.4, metalness: 0.1 
                    });
                    const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, 32, 32), sphereMat);
                    mesh.userData = { id: archivo.id }; 

                    // Etiqueta Sprite
                    const sprite = createPlanetLabel(archivo.nombre, esActivo);
                    
                    planetsGroup.add(mesh);
                    planetsGroup.add(sprite);
                    threePlanets.push({ mesh: mesh, sprite: sprite, rx: rx, ry: ry, angle: anguloFinal, speed: speed });
                });
            });
        }

        function onMouseClick3D(event) {
            const rect = renderer.domElement.getBoundingClientRect();
            mouse.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
            mouse.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
            raycaster.setFromCamera(mouse, camera);
            const intersects = raycaster.intersectObjects(planetsGroup.children.filter(c => c.type === 'Mesh'));
            if (intersects.length > 0 && intersects[0].object.userData.id) {
                window.pywebview.api.set_active_and_play(intersects[0].object.userData.id);
            }
        }

        function animate3D() {
            requestAnimationFrame(animate3D);
            if (controls) controls.update();
            if (starsObj) starsObj.rotation.y += 0.0003;

            // Animar y posicionar planetas (Billboarding automático gracias a Sprite)
            threePlanets.forEach(p => {
                p.angle += p.speed * 0.016;
                p.mesh.position.set(Math.cos(p.angle) * p.rx, Math.sin(p.angle * 2) * 1.5, Math.sin(p.angle) * p.ry);
                p.sprite.position.copy(p.mesh.position);
                p.sprite.position.y += (p.mesh.geometry.parameters.radius + 1.5);
            });

            if (renderer && scene && camera) renderer.render(scene, camera);
        }

        window.addEventListener('DOMContentLoaded', initThreeJS);
    </script>
</body>
</html>
"""

# =====================================================================
# 3. FRONTEND: VENTANA SECUNDARIA (BIBLIOTECA Y EDICIÓN)
# =====================================================================
HTML_CONTROLES = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Biblioteca Orbital</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script>
        tailwind.config = { 
            theme: { extend: { colors: { 
                surface: '#131314', 'surface-container': '#1e1f20', 'surface-container-high': '#282a2c',
                onSurface: '#e3e3e3', onSurfaceVariant: '#c4c7c5', outline: '#8e918f', outlineVariant: '#444746',
                brand: '#a8c7fa', onBrand: '#062e6f',
            }, fontFamily: { sans: ['"Google Sans Flex"', '"Google Sans Text"', 'system-ui', 'sans-serif'] }}} 
        }
    </script>
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Google+Sans:wght@400;500;700&display=swap');
        body { margin: 0; user-select: none; background-color: #131314; color: #e3e3e3; }
        ::-webkit-scrollbar { width: 6px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: #444746; border-radius: 4px; }
    </style>
</head>
<body class="flex flex-col h-screen font-sans box-border relative">
    
    <div class="p-6 pb-4 shrink-0 border-b border-outlineVariant bg-surface-container z-10 sticky top-0">
        <div class="flex justify-between items-center mb-6">
            <h1 class="text-xl font-medium tracking-wide">Biblioteca</h1>
            <div class="flex gap-2">
                <button onclick="window.pywebview.api.importar_json()" class="text-[11px] font-medium bg-surface-container-high hover:bg-outlineVariant text-onSurfaceVariant hover:text-onSurface border border-outlineVariant px-2.5 py-1 rounded transition-colors" title="Importar JSON">Imp.</button>
                <button onclick="window.pywebview.api.exportar_json()" class="text-[11px] font-medium bg-surface-container-high hover:bg-outlineVariant text-onSurfaceVariant hover:text-onSurface border border-outlineVariant px-2.5 py-1 rounded transition-colors" title="Exportar JSON">Exp.</button>
            </div>
        </div>
        
        <button onclick="elegirCarpeta()" class="w-full mb-6 px-4 py-3 bg-brand hover:bg-[#c2e7ff] rounded-full text-sm text-onBrand font-medium tracking-wide transition-colors flex items-center justify-center gap-2">
            <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path></svg>
            Elegir Carpeta Raíz
        </button>

        <div class="flex flex-col text-[11px] font-medium text-onSurfaceVariant">
            <div class="flex justify-between py-2 border-b border-outlineVariant"><span>Videos Totales</span><span class="text-onSurface" id="stat-total">0</span></div>
            <div class="flex justify-between py-2"><span>Archivo Activo</span><span class="text-brand truncate max-w-[150px] text-right" id="stat-activo">-</span></div>
        </div>
    </div>

    <div class="flex-1 overflow-y-auto px-4 py-4 bg-surface" id="lista-videos">
        <div class="text-center text-sm text-onSurfaceVariant mt-10">Selecciona una carpeta para comenzar</div>
    </div>

    <!-- MODAL DE EDICIÓN -->
    <div id="edit-modal" class="hidden fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4">
        <div class="bg-surface-container border border-outlineVariant rounded-2xl p-6 w-full max-w-sm shadow-lg">
            <h3 class="text-lg font-medium mb-4 text-onSurface">Detalles del Video</h3>
            <input type="hidden" id="edit-id">
            
            <label class="block text-xs font-medium text-onSurfaceVariant mb-1.5">Título</label>
            <input type="text" id="edit-title" class="bg-surface border border-outlineVariant rounded-md px-3 py-2 text-sm text-onSurface w-full mb-4 focus:border-brand outline-none">
            
            <label class="block text-xs font-medium text-onSurfaceVariant mb-1.5">Descripción</label>
            <textarea id="edit-desc" rows="2" class="bg-surface border border-outlineVariant rounded-md px-3 py-2 text-sm text-onSurface w-full mb-4 focus:border-brand outline-none resize-none"></textarea>
            
            <label class="block text-xs font-medium text-onSurfaceVariant mb-1.5">Nivel (Órbita)</label>
            <div class="flex justify-between items-center bg-surface border border-outlineVariant rounded-md px-4 py-3 mb-6">
                <button id="edit-lvl-1" onclick="setEditLevel(1)" class="w-5 h-5 rounded-full bg-[#a8c7fa] border-2 border-transparent transition-all" title="Nivel 1 (Exterior)"></button>
                <button id="edit-lvl-2" onclick="setEditLevel(2)" class="w-5 h-5 rounded-full bg-[#7fcfff] border-2 border-transparent transition-all" title="Nivel 2"></button>
                <button id="edit-lvl-3" onclick="setEditLevel(3)" class="w-5 h-5 rounded-full bg-[#6dd58c] border-2 border-transparent transition-all" title="Nivel 3"></button>
                <button id="edit-lvl-4" onclick="setEditLevel(4)" class="w-5 h-5 rounded-full bg-[#f2b8b5] border-2 border-transparent transition-all" title="Nivel 4"></button>
                <button id="edit-lvl-5" onclick="setEditLevel(5)" class="w-5 h-5 rounded-full bg-[#d3e3fd] border-2 border-transparent transition-all" title="Nivel 5 (Interior)"></button>
            </div>

            <div class="flex justify-end gap-2">
                <button onclick="document.getElementById('edit-modal').classList.add('hidden')" class="px-4 py-2 rounded-full text-sm font-medium text-onSurface hover:bg-surface-container-high transition-colors">Cancelar</button>
                <button onclick="guardarEdicion()" class="bg-brand text-onBrand hover:bg-[#c2e7ff] px-5 py-2 rounded-full text-sm font-medium transition-colors">Guardar</button>
            </div>
        </div>
    </div>

    <script>
        let currentFiles = [];
        let activeFileId = null;
        let edicionNivelActual = 1;
        let folderFiltro = null;

        window.addEventListener('pywebviewready', recargarDatos);

        function elegirCarpeta() { window.pywebview.api.seleccionar_carpeta(); }

        function recargarDatos() {
            window.pywebview.api.obtener_datos().then(res => {
                currentFiles = res.datos.archivos; activeFileId = res.active_id; actualizarVista();
            });
        }

        function setFolderFilter(folder) { folderFiltro = folder; actualizarVista(); }
        function setActiveAndPlay(id) { activeFileId = id; actualizarVista(); }

        function actualizarVista() {
            const activoObj = currentFiles.find(f => f.id === activeFileId);
            document.getElementById('stat-total').innerText = currentFiles.length;
            document.getElementById('stat-activo').innerText = activoObj ? activoObj.nombre : "-";
            renderLista();
        }

        function setEditLevel(lvl) {
            edicionNivelActual = lvl;
            [1, 2, 3, 4, 5].forEach(n => {
                const btn = document.getElementById('edit-lvl-' + n);
                if(n === lvl) { btn.classList.add('border-white', 'scale-125'); btn.classList.remove('opacity-40'); }
                else { btn.classList.remove('border-white', 'scale-125'); btn.classList.add('opacity-40'); }
            });
        }

        function abrirEdicion(id) {
            const archivo = currentFiles.find(f => f.id === id);
            if(!archivo) return;
            document.getElementById('edit-id').value = id;
            document.getElementById('edit-title').value = archivo.nombre;
            document.getElementById('edit-desc').value = archivo.descripcion || "";
            setEditLevel(archivo.nivel || 1);
            document.getElementById('edit-modal').classList.remove('hidden');
        }

        function guardarEdicion() {
            const id = parseInt(document.getElementById('edit-id').value);
            const titulo = document.getElementById('edit-title').value;
            const desc = document.getElementById('edit-desc').value;
            window.pywebview.api.actualizar_metadata(id, titulo, desc, edicionNivelActual);
            document.getElementById('edit-modal').classList.add('hidden');
        }

        function toggleFolder(id) {
            const el = document.getElementById(id);
            const arrow = document.getElementById('arrow-' + id);
            if (el.style.display === 'none') { el.style.display = 'block'; if(arrow) arrow.style.transform = 'rotate(0deg)'; } 
            else { el.style.display = 'none'; if(arrow) arrow.style.transform = 'rotate(-90deg)'; }
        }

        function renderLista() {
            const lista = document.getElementById('lista-videos');
            if (currentFiles.length === 0) { lista.innerHTML = '<div class="text-center text-sm text-onSurfaceVariant mt-10">Carpeta vacía</div>'; return; }

            const carpetas = {};
            currentFiles.forEach(f => { if (!carpetas[f.carpeta]) carpetas[f.carpeta] = []; carpetas[f.carpeta].push(f); });

            let html = `
            <div class="mb-2">
                <div class="flex items-center gap-2 mb-3 px-2 border-b border-outlineVariant pb-2 cursor-pointer group" onclick="toggleFolder('folder-general')">
                    <svg id="arrow-folder-general" class="w-4 h-4 text-onSurfaceVariant group-hover:text-onSurface transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.5 8.25l-7.5 7.5-7.5-7.5" /></svg>
                    <span class="text-lg">🪐</span>
                    <h2 class="text-sm font-medium text-onSurface flex-1">General</h2>
                    <button onclick="event.stopPropagation(); window.pywebview.api.play_folder(null)" class="text-brand hover:bg-[#c2e7ff] hover:text-[#004a77] p-1 rounded transition-colors ${folderFiltro === null ? 'opacity-100 bg-[#1f3760]' : 'opacity-0 group-hover:opacity-100'}" title="Reproducir Todo">▶</button>
                </div>
                <div id="folder-general" style="display: block;">`;

            for (const [nombreCarpeta, archivos] of Object.entries(carpetas)) {
                const safeId = 'folder-' + nombreCarpeta.replace(/[^a-zA-Z0-9]/g, '') + Math.random().toString(36).substr(2, 5);
                const isFolderActive = folderFiltro === nombreCarpeta;
                
                html += `
                <div class="mb-4 pl-4 border-l border-outlineVariant ml-3">
                    <div class="flex items-center gap-2 mb-2 px-1 cursor-pointer group" onclick="toggleFolder('${safeId}')">
                        <svg id="arrow-${safeId}" class="w-3 h-3 text-onSurfaceVariant group-hover:text-onSurface transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.5 8.25l-7.5 7.5-7.5-7.5" /></svg>
                        <span class="text-sm">📁</span>
                        <h3 class="text-xs font-medium ${isFolderActive ? 'text-brand' : 'text-onSurfaceVariant'} flex-1 group-hover:text-onSurface transition-colors">${nombreCarpeta}</h3>
                        <button onclick="event.stopPropagation(); window.pywebview.api.play_folder('${nombreCarpeta}')" class="text-brand hover:bg-[#c2e7ff] hover:text-[#004a77] p-1 rounded transition-colors ${isFolderActive ? 'opacity-100 bg-[#1f3760]' : 'opacity-0 group-hover:opacity-100'}" title="Reproducir Carpeta">▶</button>
                    </div>
                    <div id="${safeId}" style="display: block;" class="pl-2">`;

                archivos.forEach(f => {
                    const isActivo = f.id === activeFileId;
                    html += `
                    <div class="flex flex-col p-2.5 mb-1.5 rounded-lg transition-colors cursor-pointer ${isActivo ? 'bg-[#1f3760] border border-brand' : 'bg-surface-container border border-transparent hover:bg-surface-container-high'}" onclick="window.pywebview.api.set_active_and_play(${f.id})">
                        <div class="flex items-center justify-between">
                            <div class="flex items-center gap-3 overflow-hidden">
                                <div class="w-2 h-2 rounded-full shrink-0 ${f.color}"></div>
                                <span class="truncate text-xs ${isActivo ? 'text-brand font-medium' : 'text-onSurface'}" title="${f.nombre}">${f.nombre}</span>
                            </div>
                            <button onclick="event.stopPropagation(); abrirEdicion(${f.id})" class="text-onSurfaceVariant hover:text-onSurface p-1 ml-2 shrink-0 transition-colors" title="Editar">
                                <svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" /></svg>
                            </button>
                        </div>
                    </div>`;
                });
                html += `</div></div>`;
            }
            html += `</div></div>`; 
            lista.innerHTML = html;
        }
    </script>
</body>
</html>
"""

# =====================================================================
# 4. INICIO DE LA APP MULTI-VENTANA
# =====================================================================
if __name__ == '__main__':
    api_backend = BackendAPI()
    
    ventana_universo = webview.create_window(
        title='Universo Orbital - Reproductor', 
        html=HTML_UNIVERSO, 
        js_api=api_backend,
        width=1200, 
        height=900,
        background_color='#131314' 
    )
    
    ventana_controles = webview.create_window(
        title='Biblioteca Orbital', 
        html=HTML_CONTROLES, 
        js_api=api_backend,
        width=400, 
        height=900,
        x=50, 
        y=50,
        background_color='#1e1f20' 
    )
    
    print("Iniciando CloudStream Orbital 3D...")
    webview.start(http_server=True)