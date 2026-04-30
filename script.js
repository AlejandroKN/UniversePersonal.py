let currentFiles = [];
let activeFileId = null;
let folderFiltro = null;
let playlistActual = [];
let playlistIndex = -1;
let isShuffle = false;
let historialShuffle = [];
let indiceHistorial = -1;
let nivelesFiltro = new Set();
let isPaused = false;
let animationFrameId;

const player = document.getElementById('main-player');
player.onended = () => window.reproducirSiguiente();

// --- DRAG, PAN Y ZOOM 3D ---
const space = document.getElementById('espacio-profundo');
let isDrag = false, startX, startY;
let rotX = 60, rotZ = 0, scale = 1;

space.addEventListener('mousedown', e => {
    if(e.target.closest('#el-sol') || e.target.closest('#universo-sidebar') || e.target.closest('#btn-open-sidebar') || e.target.closest('#btn-pause-anim')) return; 
    isDrag = true; startX = e.clientX; startY = e.clientY;
    space.classList.remove('cursor-grab'); space.classList.add('cursor-grabbing');
});

window.addEventListener('mouseup', () => {
    isDrag = false; space.classList.remove('cursor-grabbing'); space.classList.add('cursor-grab');
});

window.addEventListener('mousemove', e => {
    if(!isDrag) return;
    rotZ += (e.clientX - startX) * 0.3;
    rotX -= (e.clientY - startY) * 0.3;
    rotX = Math.max(0, Math.min(rotX, 85)); 
    startX = e.clientX; startY = e.clientY;
});

space.addEventListener('wheel', e => {
    e.preventDefault(); scale += e.deltaY * -0.001; scale = Math.max(0.3, Math.min(scale, 3.5)); 
});

// --- LÓGICA DE DETENCIÓN (PAUSA 3D) ---
window.togglePause = function() {
    isPaused = !isPaused;
    document.getElementById('icon-pause').classList.toggle('hidden', isPaused);
    document.getElementById('icon-play').classList.toggle('hidden', !isPaused);
    const btn = document.getElementById('btn-pause-anim');
    btn.classList.toggle('bg-rose-600/80', isPaused);
    btn.classList.toggle('text-white', isPaused);
    btn.classList.toggle('bg-surface-container', !isPaused);
    btn.classList.toggle('text-onSurface', !isPaused);
};

// --- PROYECCIÓN MATEMÁTICA Y Z-INDEX ---
let threePlanets = [];

function animatePlanets() {
    if (!isPaused) {
        threePlanets.forEach(p => {
            p.angle += p.speed;
            if (p.angle > Math.PI * 2) p.angle -= Math.PI * 2;
        });
        document.querySelector('.starfield').style.transform = `rotate(${Date.now() * 0.005}deg)`;
        document.querySelector('.starfield-2').style.transform = `rotate(${Date.now() * 0.002}deg)`;
    }

    const rxRad = rotX * Math.PI / 180;
    const rzRad = rotZ * Math.PI / 180;

    threePlanets.forEach(p => {
        const localX = Math.cos(p.angle) * p.rx;
        const localY = Math.sin(p.angle) * p.ry;

        const x1 = localX * Math.cos(rzRad) - localY * Math.sin(rzRad);
        const y1 = localX * Math.sin(rzRad) + localY * Math.cos(rzRad);
        
        const projectedX = x1;
        const projectedY = y1 * Math.cos(rxRad);
        const zDepth = y1 * Math.sin(rxRad);

        p.wrapper.style.transform = `translate(calc(-50% + ${projectedX}vmin), calc(-50% + ${projectedY}vmin))`;
        p.wrapper.style.zIndex = Math.floor(zDepth * 100) + 5000;
    });

    document.getElementById('universo-3d').style.transform = `translate(-50%, -50%) scale(${scale}) rotateX(${rotX}deg) rotateZ(${rotZ}deg)`;
    document.getElementById('contenedor-planetas').style.transform = `translate(-50%, -50%) scale(${scale})`;

    animationFrameId = requestAnimationFrame(animatePlanets);
}

// --- MANEJO DE DATOS GLOBAL ---
window.recargarDatos = function() {
    window.pywebview.api.obtener_datos().then(res => {
        currentFiles = res.datos.archivos;
        activeFileId = res.active_id;
        construirPlaylist(); 
        renderOrbitasYPlanetas(); 
        renderSidebarFolders();
    });
};

window.setFolderFilter = function(folder) {
    folderFiltro = folder;
    construirPlaylist();
    if (playlistActual.length > 0) {
        if (isShuffle) {
            barajarAleatorio();
            window.pywebview.api.set_active_and_play(historialShuffle[0]);
        } else {
            window.pywebview.api.set_active_and_play(playlistActual[0].id);
        }
    } else {
        window.cerrarReproductor();
    }
    renderSidebarFolders(); 
};

window.abrirEdicion = function(id) {
    console.log("Para editar los detalles, por favor utiliza la ventana secundaria 'Biblioteca Orbital'.");
};

window.addEventListener('pywebviewready', () => {
    window.recargarDatos();
    animatePlanets(); 
});

window.toggleSidebar = function() {
    const sb = document.getElementById('universo-sidebar');
    if(sb.classList.contains('-translate-x-full')) sb.classList.remove('-translate-x-full');
    else sb.classList.add('-translate-x-full');
};

function construirPlaylist() {
    let fuente = currentFiles;
    if (folderFiltro) fuente = fuente.filter(v => v.carpeta === folderFiltro);
    if (nivelesFiltro.size > 0) playlistActual = fuente.filter(v => nivelesFiltro.has(v.nivel)); else playlistActual = fuente;
    if (activeFileId) playlistIndex = playlistActual.findIndex(v => v.id === activeFileId); else playlistIndex = -1;
    actualizarUI();
}

window.reproducirSiguiente = function() {
    if (playlistActual.length === 0) return;
    if (isShuffle) {
        if (indiceHistorial >= historialShuffle.length - 1 || historialShuffle.length === 0) barajarAleatorio(); else indiceHistorial++;
        window.pywebview.api.set_active_and_play(historialShuffle[indiceHistorial]);
    } else {
        if (playlistIndex < playlistActual.length - 1) { playlistIndex++; window.pywebview.api.set_active_and_play(playlistActual[playlistIndex].id); }
    }
}

window.reproducirAnterior = function() {
    if (playlistActual.length === 0) return;
    if (isShuffle) {
        if (indiceHistorial > 0) { indiceHistorial--; window.pywebview.api.set_active_and_play(historialShuffle[indiceHistorial]); }
    } else {
        if (playlistIndex > 0) { playlistIndex--; window.pywebview.api.set_active_and_play(playlistActual[playlistIndex].id); }
    }
}

function barajarAleatorio() {
    let ids = playlistActual.map(v => v.id);
    for (let i = ids.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [ids[i], ids[j]] = [ids[j], ids[i]]; }
    historialShuffle = ids; indiceHistorial = 0;
}

window.toggleShuffle = function() {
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

window.togglePlayPause = function() { if(player.paused) player.play(); else player.pause(); }

window.toggleNivel = function(nivel) {
    if (nivel === 'all') nivelesFiltro.clear();
    else { if (nivelesFiltro.has(nivel)) nivelesFiltro.delete(nivel); else nivelesFiltro.add(nivel); if (nivelesFiltro.size === 5) nivelesFiltro.clear(); }
    const btnAll = document.getElementById('btn-lvl-all');
    if (nivelesFiltro.size === 0) { btnAll.classList.replace('bg-surface-container', 'bg-brand'); btnAll.classList.replace('text-onSurface', 'text-onBrand'); } 
    else { btnAll.classList.replace('bg-brand', 'bg-surface-container'); btnAll.classList.replace('text-onBrand', 'text-onSurface'); }
    for(let i=1; i<=5; i++) {
        const btn = document.getElementById(`btn-lvl-${i}`);
        if(nivelesFiltro.size === 0 || nivelesFiltro.has(i)) { btn.classList.remove('opacity-40'); btn.classList.add('opacity-100'); } 
        else { btn.classList.add('opacity-40'); btn.classList.remove('opacity-100'); }
    }
    construirPlaylist(); if(isShuffle) barajarAleatorio(); renderOrbitasYPlanetas();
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

window.setActiveAndPlay = function(id) {
    activeFileId = id; construirPlaylist();
    const archivo = currentFiles.find(f => f.id === id);
    if(archivo) {
        if(isShuffle) { if(!historialShuffle.includes(id)) barajarAleatorio(); historialShuffle = historialShuffle.filter(x => x !== id); historialShuffle.unshift(id); indiceHistorial = 0; } 
        else { playlistIndex = playlistActual.findIndex(x => x.id === id); }
        renderOrbitasYPlanetas(); renderSidebarFolders(); lanzarVideoEnElSol(archivo);
    }
};

window.cerrarReproductor = function() {
    player.pause(); activeFileId = null;
    const sol = document.getElementById('el-sol');
    const placeholder = document.getElementById('sol-placeholder');
    const overlay = document.getElementById('player-overlay');
    const btnSidebar = document.getElementById('btn-open-sidebar');
    const btnPause = document.getElementById('btn-pause-anim');
    
    sol.classList.add('w-32', 'aspect-square', 'rounded-full', 'border-[2px]');
    sol.classList.remove('w-[90%]', 'max-w-6xl', 'aspect-video', 'rounded-xl', 'border-0');
    
    // FIX SUPERPOSICIÓN: Removemos las clases que aseguran el reproductor al frente
    sol.classList.remove('reproductor-activo');
    overlay.classList.remove('reproductor-activo');
    document.getElementById('contenedor-planetas').classList.remove('planetas-fondo');

    placeholder.classList.remove('hidden');
    player.classList.add('hidden');
    overlay.classList.add('hidden');
    btnSidebar.classList.remove('hidden');
    if(btnPause) btnPause.classList.remove('hidden');
    renderOrbitasYPlanetas(); renderSidebarFolders();
};

function lanzarVideoEnElSol(archivo) {
    const sol = document.getElementById('el-sol');
    const placeholder = document.getElementById('sol-placeholder');
    const overlay = document.getElementById('player-overlay');
    const btnSidebar = document.getElementById('btn-open-sidebar');
    const btnPause = document.getElementById('btn-pause-anim');
    
    sol.classList.remove('w-32', 'aspect-square', 'rounded-full', 'border-[2px]');
    sol.classList.add('w-[90%]', 'max-w-6xl', 'aspect-video', 'rounded-xl', 'border-0');
    
    // FIX SUPERPOSICIÓN: Añadimos las clases para elevar el reproductor y atenuar los planetas
    sol.classList.add('reproductor-activo');
    overlay.classList.add('reproductor-activo');
    document.getElementById('contenedor-planetas').classList.add('planetas-fondo');

    placeholder.classList.add('hidden');
    player.classList.remove('hidden');
    overlay.classList.remove('hidden');
    btnSidebar.classList.add('hidden'); 
    if(btnPause) btnPause.classList.add('hidden');
    document.getElementById('universo-sidebar').classList.add('-translate-x-full'); 

    player.src = archivo.url_stream;
    player.play().catch(e => console.log("Autoplay interact", e));
    actualizarUI();
}

function renderOrbitasYPlanetas() {
    const contOrbitas = document.getElementById('contenedor-orbitas');
    const contPlanetas = document.getElementById('planetas-nodos');
    contOrbitas.innerHTML = ''; contPlanetas.innerHTML = ''; threePlanets = [];

    if(playlistActual.length === 0) return;

    const niveles = [...new Set(playlistActual.map(a => a.nivel))].sort((a,b) => a-b);
    
    niveles.forEach((nivel, index) => {
        const safeNivel = Math.min(Math.max(nivel, 1), 5);
        const invertedIndex = 5 - safeNivel; 

        const reproductorActivo = activeFileId !== null;
        const baseSize = reproductorActivo ? 95 : 35; 
        const gap = reproductorActivo ? 15 : 25; 
        
        const porcentajeTamano = baseSize + (invertedIndex * gap); 
        const speed = (0.15 + (invertedIndex * 0.05)) * 0.016; 
        
        const archivosEnNivel = playlistActual.filter(a => a.nivel === nivel);
        
        const linea = document.createElement('div');
        linea.className = `absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border-[1.5px] border-dashed border-outlineVariant pointer-events-none ${reproductorActivo ? 'opacity-30' : 'opacity-100'} transition-opacity duration-1000`;
        linea.style.width = `${porcentajeTamano}vmin`;
        linea.style.height = `${porcentajeTamano}vmin`;
        contOrbitas.appendChild(linea);
        
        archivosEnNivel.forEach((archivo, i) => {
            const anguloFinal = (2 * Math.PI / archivosEnNivel.length) * i + (Math.random() * 0.2); 
            const esActivo = archivo.id === activeFileId;
            
            const wrapper = document.createElement('div');
            wrapper.className = 'absolute top-1/2 left-1/2 flex flex-col items-center justify-center transition-transform duration-100 ease-linear pointer-events-none';
            
            const scaleClass = esActivo ? 'scale-[1.8] ring-2 ring-brand' : 'hover:scale-125';
            const textClasses = esActivo ? 'opacity-100 bg-surface-container text-brand font-medium border border-brand' : 'opacity-0 group-hover:opacity-100 bg-surface-container/80 text-onSurface border border-outlineVariant';

            wrapper.innerHTML = `
                <div class="flex flex-col items-center justify-center cursor-pointer group pointer-events-auto" onclick="window.pywebview.api.set_active_and_play(${archivo.id})">
                    <div class="relative ${archivo.size} transition-all duration-300 ${scaleClass}">
                        <div class="planet-sphere ${archivo.color}" style="box-shadow: 0 0 25px ${archivo.shadow}"></div>
                    </div>
                    <span class="absolute top-8 text-[11px] tracking-wide whitespace-nowrap px-2.5 py-1 rounded backdrop-blur-md transition-all duration-300 ${textClasses}">
                        ${archivo.nombre}
                    </span>
                </div>
            `;
            contPlanetas.appendChild(wrapper);
            
            threePlanets.push({
                wrapper: wrapper,
                rx: porcentajeTamano / 2,
                ry: porcentajeTamano / 2,
                angle: anguloFinal,
                speed: speed
            });
        });
    });
}

// --- GENERACIÓN RECURSIVA DE DIRECTORIOS ---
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
        f.carpetas_ruta.forEach(c => {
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
            <span class="text-lg">🪐</span><h2 class="text-sm font-medium text-onSurface flex-1">General</h2>
            <button onclick="event.stopPropagation(); window.pywebview.api.play_folder(null)" class="text-brand hover:bg-[#c2e7ff] p-1 rounded transition-colors opacity-0 group-hover:opacity-100" title="Reproducir Todo">▶</button>
        </div>`;
    } else {
        html += `
        <div class="flex items-center gap-2 mb-2 px-1 cursor-pointer group" onclick="window.toggleFolder('${pathId}')">
            <svg id="arrow-${pathId}" class="w-3 h-3 text-onSurfaceVariant group-hover:text-onSurface transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.5 8.25l-7.5 7.5-7.5-7.5" /></svg>
            <span class="text-xs">📁</span><h3 class="text-xs font-medium text-onSurfaceVariant flex-1 group-hover:text-onSurface transition-colors">${node.nombre}</h3>
            <button onclick="event.stopPropagation(); window.pywebview.api.play_folder('${node.ruta_string.replace(/\\/g, '\\\\')}')" class="text-brand hover:bg-[#c2e7ff] p-1 rounded transition-colors opacity-0 group-hover:opacity-100" title="Reproducir Carpeta">▶</button>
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

function renderSidebarFolders() {
    if (currentFiles.length === 0) return;
    const tree = buildTree(currentFiles);
    document.getElementById('sidebar-lista-videos').innerHTML = renderNodeHTML(tree, true, 'folder-general');
}