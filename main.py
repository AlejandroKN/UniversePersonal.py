import sys
import os
import json
import http.server
import socketserver
import threading
import urllib.parse
import re

# =====================================================================
# VERIFICACIÓN DE ENTORNO Y DEPENDENCIAS
# =====================================================================
try:
    import webview
except ImportError:
    print("\n[ERROR CRÍTICO] La librería 'pywebview' no está instalada.")
    print("Por favor, instala la dependencia ejecutando: pip install pywebview\n")
    sys.exit(1)

# =====================================================================
# SERVIDOR LOCAL DE STREAMING DE VIDEO (Soporta Range Requests)
# =====================================================================
class RangeRequestHandler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = urllib.parse.unquote(path)
        # Soporte seguro para rutas de Windows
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
            # Ignoramos cierres de conexión (WinError 10053/10054) causados por 
            # saltos de tiempo o cambio de videos en el reproductor.
            pass

    def log_message(self, format, *args):
        # Consola limpia para depuración de UI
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
# 1. EL BACKEND (LÓGICA ORBITAL, RECURSIVIDAD Y RUTAS SEGURAS)
# =====================================================================
class BackendAPI:
    def __init__(self):
        self.server_port = start_local_server()
        
        # Rutas estrictamente declaradas como raw strings
        self.db_file = r"biblioteca_orbital.json"
        
        self.colors = ["bg-[#a8c7fa]", "bg-[#7fcfff]", "bg-[#6dd58c]", "bg-[#f2b8b5]", "bg-[#d3e3fd]", "bg-[#c4c7c5]"]
        self.shadows = ["rgba(168,199,250,0.5)", "rgba(127,207,255,0.5)", "rgba(109,213,140,0.5)", "rgba(242,184,181,0.5)", "rgba(211,227,253,0.5)", "rgba(196,199,197,0.5)"]
        self.colors_hex = [0xa8c7fa, 0x7fcfff, 0x6dd58c, 0xf2b8b5, 0xd3e3fd, 0xc4c7c5]
        self.sizes = ["w-4 h-4", "w-5 h-5", "w-6 h-6", "w-7 h-7"]
        
        self.db = self._cargar_db()
        self.current_data = {"ruta": r"Ninguna", "archivos": []}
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
        window = webview.windows[0] 
        result = window.create_file_dialog(webview.FileDialog.FOLDER)
        if not result: return
        
        ruta_base = r"" + result[0] # Forzar a raw string format logic
        self.current_data = self._escanear_directorio(ruta_base)
        self.active_id = None
        self._broadcast_js("window.recargarDatos()")

    def _escanear_directorio(self, raiz):
        """Inicializa el proceso de escaneo recursivo"""
        archivos_encontrados = []
        raiz_abs = r"" + os.path.abspath(raiz)
        
        # Llamada a la función recursiva
        self._escanear_recursivo(raiz_abs, raiz_abs, archivos_encontrados, 1)
        
        return {"ruta": raiz_abs, "archivos": archivos_encontrados}

    def _escanear_recursivo(self, dir_actual, raiz, lista_resultados, current_id):
        """Función recursiva para procesar subdirectorios sin límite de profundidad"""
        ext_validas = ('.mp4', '.mkv', '.webm', '.ogg')
        
        try:
            for item in os.listdir(dir_actual):
                ruta_completa = r"" + os.path.join(dir_actual, item).replace('\\', '/')
                
                # Si es carpeta, se llama a sí misma
                if os.path.isdir(ruta_completa):
                    current_id = self._escanear_recursivo(ruta_completa, raiz, lista_resultados, current_id)
                
                # Si es archivo de video, lo procesa
                else:
                    if item.lower().endswith(ext_validas):
                        rel_path = os.path.relpath(dir_actual, raiz)
                        nivel_calculado = 1 if rel_path == '.' else len(rel_path.split(os.sep)) + 1
                        carpetas_array = rel_path.split(os.sep) if rel_path != '.' else []
                        carpeta_nombre = "Raíz" if rel_path == '.' else os.path.basename(dir_actual)
                        
                        url_stream = f"http://127.0.0.1:{self.server_port}/{ruta_completa}"
                        
                        meta = self.db["metadata"].get(ruta_completa, {})
                        titulo = meta.get("titulo", item)
                        desc = meta.get("desc", "")
                        nivel = meta.get("nivel", nivel_calculado)
                        
                        nivel_seguro = max(1, min(nivel, 5))
                        color_idx = (nivel_seguro - 1) % len(self.colors)
                        size_idx = (nivel_seguro - 1) % len(self.sizes)
                        
                        lista_resultados.append({
                            "id": current_id,
                            "nombre": titulo,
                            "archivo_original": item,
                            "descripcion": desc,
                            "nivel": nivel_seguro,
                            "carpetas_ruta": carpetas_array,
                            "carpeta": carpeta_nombre,
                            "color": self.colors[color_idx],
                            "color_hex": self.colors_hex[color_idx],
                            "shadow": self.shadows[color_idx],
                            "size": self.sizes[size_idx],
                            "ruta": ruta_completa,
                            "url_stream": url_stream
                        })
                        current_id += 1
                        
        except PermissionError:
            pass # Ignora las carpetas del sistema sin permisos
            
        return current_id

    def actualizar_metadata(self, file_id, titulo, desc, nivel):
        archivo = next((f for f in self.current_data["archivos"] if f["id"] == file_id), None)
        if archivo:
            archivo["nombre"] = titulo
            archivo["descripcion"] = desc
            archivo["nivel"] = nivel
            
            nivel_seguro = max(1, min(nivel, 5))
            color_idx = (nivel_seguro - 1) % len(self.colors)
            size_idx = (nivel_seguro - 1) % len(self.sizes)
            archivo["color"] = self.colors[color_idx]
            archivo["color_hex"] = self.colors_hex[color_idx]
            archivo["shadow"] = self.shadows[color_idx]
            archivo["size"] = self.sizes[size_idx]

            self.db["metadata"][archivo["ruta"]] = {
                "titulo": titulo, "desc": desc, "nivel": nivel
            }
            self._guardar_db()
            self._broadcast_js("window.recargarDatos()")

    def exportar_json(self):
        window = webview.windows[0]
        result = window.create_file_dialog(webview.FileDialog.SAVE, save_filename='biblioteca_orbital.json')
        if result:
            ruta_save = r"" + result[0]
            with open(ruta_save, 'w', encoding='utf-8') as f:
                json.dump(self.db, f, indent=4, ensure_ascii=False)
            return True
        return False

    def importar_json(self):
        window = webview.windows[0]
        result = window.create_file_dialog(webview.FileDialog.OPEN, file_types=('Archivos JSON (*.json)',))
        if result:
            try:
                ruta_open = r"" + result[0]
                with open(ruta_open, 'r', encoding='utf-8') as f:
                    nueva_db = json.load(f)
                    if "metadata" in nueva_db:
                        self.db = nueva_db
                        self._guardar_db()
                        if self.current_data["ruta"] != "Ninguna":
                            self.current_data = self._escanear_directorio(self.current_data["ruta"])
                        self._broadcast_js("window.recargarDatos()")
                        return True
            except: pass
        return False

    def set_active_and_play(self, file_id):
        self.active_id = file_id
        self._broadcast_js(f"window.setActiveAndPlay({file_id})")

    def play_folder(self, folder_name):
        val = "null" if folder_name is None else f"'{folder_name}'"
        self._broadcast_js(f"window.setFolderFilter({val})")

    def _broadcast_js(self, js_code):
        for window in webview.windows:
            window.evaluate_js(js_code)


# =====================================================================
# INTERFAZ INCORPORADA PARA VENTANA SECUNDARIA (CONTROLES)
# =====================================================================
HTML_CONTROLES = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>Biblioteca Orbital</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script>
        tailwind.config = { theme: { extend: { colors: { 
            surface: '#131314', 'surface-container': '#1e1f20', 'surface-container-high': '#282a2c',
            onSurface: '#e3e3e3', onSurfaceVariant: '#c4c7c5', outline: '#8e918f', outlineVariant: '#444746',
            brand: '#a8c7fa', onBrand: '#062e6f',
        }}}}
    </script>
    <style>
        body { margin: 0; user-select: none; background-color: #0f172a; color: #e3e3e3; font-family: sans-serif; }
        ::-webkit-scrollbar { width: 6px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: #444746; border-radius: 4px; }
    </style>
</head>
<body class="flex flex-col h-screen box-border relative">
    
    <div class="p-6 pb-4 shrink-0 border-b border-outlineVariant bg-surface-container z-10 sticky top-0">
        <div class="flex justify-between items-center mb-6">
            <h1 class="text-xl font-medium tracking-wide">Biblioteca</h1>
            <div class="flex gap-2">
                <button onclick="window.pywebview.api.importar_json()" class="text-[11px] font-medium bg-surface-container-high hover:bg-outlineVariant text-onSurfaceVariant hover:text-onSurface border border-outlineVariant px-2.5 py-1 rounded transition-colors" title="Importar JSON">Imp.</button>
                <button onclick="window.pywebview.api.exportar_json()" class="text-[11px] font-medium bg-surface-container-high hover:bg-outlineVariant text-onSurfaceVariant hover:text-onSurface border border-outlineVariant px-2.5 py-1 rounded transition-colors" title="Exportar JSON">Exp.</button>
            </div>
        </div>
        
        <button onclick="window.pywebview.api.seleccionar_carpeta()" class="w-full mb-6 px-4 py-3 bg-brand hover:bg-[#c2e7ff] rounded-full text-sm text-onBrand font-medium tracking-wide transition-colors flex items-center justify-center gap-2">
            <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path></svg>
            Elegir Carpeta Raíz
        </button>

        <div class="flex flex-col text-[11px] font-medium text-onSurfaceVariant">
            <div class="flex justify-between py-2 border-b border-outlineVariant"><span>Videos Totales</span><span class="text-onSurface" id="stat-total">0</span></div>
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
        let currentFiles = []; let activeFileId = null; let edicionNivelActual = 1; let folderFiltro = null;
        window.addEventListener('pywebviewready', window.recargarDatos);

        window.recargarDatos = function() {
            window.pywebview.api.obtener_datos().then(res => {
                currentFiles = res.datos.archivos; activeFileId = res.active_id;
                document.getElementById('stat-total').innerText = currentFiles.length;
                renderLista();
            });
        };

        window.setActiveAndPlay = function(id) {
            activeFileId = id;
            actualizarVista();
        };

        window.setFolderFilter = function(folder) {
            folderFiltro = folder;
            actualizarVista();
        };

        function actualizarVista() {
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

        window.abrirEdicion = function(id) {
            const archivo = currentFiles.find(f => f.id === id);
            if(!archivo) return;
            document.getElementById('edit-id').value = id;
            document.getElementById('edit-title').value = archivo.nombre;
            document.getElementById('edit-desc').value = archivo.descripcion || "";
            setEditLevel(archivo.nivel || 1);
            document.getElementById('edit-modal').classList.remove('hidden');
        };

        function guardarEdicion() {
            window.pywebview.api.actualizar_metadata(
                parseInt(document.getElementById('edit-id').value),
                document.getElementById('edit-title').value,
                document.getElementById('edit-desc').value,
                edicionNivelActual
            );
            document.getElementById('edit-modal').classList.add('hidden');
        }

        window.toggleFolder = function(id) {
            const el = document.getElementById(id);
            const arrow = document.getElementById('arrow-' + id);
            if (el.style.display === 'none') { el.style.display = 'block'; if(arrow) arrow.style.transform = 'rotate(0deg)'; } 
            else { el.style.display = 'none'; if(arrow) arrow.style.transform = 'rotate(-90deg)'; }
        };

        function buildTree(archivos) {
            const tree = { nombre: 'General', carpetas: {}, archivos: [], ruta_string: 'null' };
            archivos.forEach(f => {
                let currentNode = tree;
                f.carpetas_ruta.forEach((c, index) => {
                    if (!currentNode.carpetas[c]) currentNode.carpetas[c] = { nombre: c, carpetas: {}, archivos: [], ruta_string: c };
                    currentNode = currentNode.carpetas[c];
                });
                currentNode.archivos.push(f);
            });
            return tree;
        }

        function renderNodeHTML(node, isRoot = false, pathId = 'root') {
            let html = `<div class="${isRoot ? 'mb-2' : 'mb-3 pl-3 border-l border-outlineVariant ml-2'}">`;
            
            if (isRoot) {
                html += `
                <div class="flex items-center gap-2 mb-3 px-2 border-b border-outlineVariant pb-2 cursor-pointer group" onclick="window.toggleFolder('${pathId}')">
                    <svg id="arrow-${pathId}" class="w-4 h-4 text-onSurfaceVariant group-hover:text-onSurface transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.5 8.25l-7.5 7.5-7.5-7.5" /></svg>
                    <span class="text-lg">🪐</span>
                    <h2 class="text-sm font-medium text-onSurface flex-1">General</h2>
                    <button onclick="event.stopPropagation(); window.pywebview.api.play_folder(null)" class="text-brand hover:bg-[#c2e7ff] p-1 rounded transition-colors opacity-0 group-hover:opacity-100" title="Reproducir Todo">▶</button>
                </div>`;
            } else {
                html += `
                <div class="flex items-center gap-2 mb-2 px-1 cursor-pointer group" onclick="window.toggleFolder('${pathId}')">
                    <svg id="arrow-${pathId}" class="w-3 h-3 text-onSurfaceVariant group-hover:text-onSurface transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.5 8.25l-7.5 7.5-7.5-7.5" /></svg>
                    <span class="text-xs">📁</span>
                    <h3 class="text-xs font-medium text-onSurfaceVariant flex-1 group-hover:text-onSurface transition-colors">${node.nombre}</h3>
                    <button onclick="event.stopPropagation(); window.pywebview.api.play_folder('${node.ruta_string}')" class="text-brand hover:bg-[#c2e7ff] p-1 rounded transition-colors opacity-0 group-hover:opacity-100" title="Reproducir Carpeta">▶</button>
                </div>`;
            }

            html += `<div id="${pathId}" style="display: block;" class="${isRoot ? '' : 'pl-2'}">`;
            
            for (const [key, childNode] of Object.entries(node.carpetas)) {
                html += renderNodeHTML(childNode, false, pathId + '-' + key.replace(/[^a-zA-Z0-9]/g, ''));
            }

            node.archivos.forEach(f => {
                const isActivo = f.id === activeFileId;
                html += `
                <div class="flex flex-col p-2.5 mb-1.5 rounded-lg transition-colors cursor-pointer ${isActivo ? 'bg-[#1f3760] border border-brand' : 'bg-surface-container hover:bg-surface-container-high border border-transparent'}" onclick="window.pywebview.api.set_active_and_play(${f.id})">
                    <div class="flex items-center justify-between">
                        <div class="flex items-center gap-3 overflow-hidden">
                            <div class="w-2 h-2 rounded-full shrink-0 ${f.color}"></div>
                            <span class="truncate text-xs ${isActivo ? 'text-brand font-medium' : 'text-onSurface'}" title="${f.nombre}">${f.nombre}</span>
                        </div>
                        <button onclick="event.stopPropagation(); window.abrirEdicion(${f.id})" class="text-onSurfaceVariant hover:text-onSurface p-1 ml-2 shrink-0 transition-colors" title="Editar">
                            <svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" /></svg>
                        </button>
                    </div>
                </div>`;
            });
            html += `</div></div>`;
            return html;
        }

        function renderLista() {
            if (currentFiles.length === 0) return;
            const tree = buildTree(currentFiles);
            document.getElementById('lista-videos').innerHTML = renderNodeHTML(tree, true, 'folder-general');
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
    
    # 1. Ventana Principal vinculada a Módulo 2 (index.html), Módulo 3 y 4
    ventana_universo = webview.create_window(
        title='Universo Orbital 3D', 
        url='index.html',
        js_api=api_backend,
        width=1280, 
        height=720,
        background_color='#131314' 
    )
    
    # 2. Ventana Secundaria 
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