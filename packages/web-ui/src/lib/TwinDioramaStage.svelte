<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	import type * as ThreeTypes from 'three';
	import type { DrawerRequest } from '$lib/data';
	import { hasTwinBathymetry } from '$lib/twinSchema';
	import type {
		DecodedTwinGrids,
		TwinBundle,
		TwinPalettePreset,
		TwinTerrainPalettes,
		TwinWorkshopManifest
	} from '$lib/twinSchema';
	import {
		TWIN_AMBIENT_HONESTY_NOTE,
		TWIN_SEASON_HONESTY_NOTE,
		type TwinAmbientPlacement,
		type TwinAssembly
	} from '$lib/twinAssembler';
	import {
		TWIN_CAMERA_DISTANCE,
		TWIN_CAMERA_PITCH_DEG,
		TWIN_CAMERA_YAW_DEG,
		TWIN_CLEAR_ALPHA,
		TWIN_CLEAR_COLOR,
		TWIN_MAX_DPR,
		TWIN_MAX_PITCH_DEG,
		TWIN_MAX_YAW_DEG,
		TWIN_MAX_ZOOM,
		TWIN_MIN_PITCH_DEG,
		TWIN_MIN_YAW_DEG,
		TWIN_MIN_ZOOM,
		buildContourBuffersAsync,
		buildDepthSliceBuffers,
		buildEntityBuffers,
		buildFallbackDiagram,
		buildTerrainBuffers,
		buildCutawayBuffers,
		buildWaterBuffers,
		clamp,
		computeTwinLayout,
		defaultPresetName,
		resolvePalettePreset,
		scenarioMetrics,
		scenarioSliderBounds,
		selectWaterOptics,
		twinFogRange,
		yieldToMainThread,
		type TwinLayout,
		type TwinSceneBuffers
	} from '$lib/twinRenderer';
	import {
		buildBathymetryRequest,
		buildEntityRequest,
		buildGeologyRequest,
		buildTerrainRequest,
		buildWaterRequest
	} from '$lib/twinEvidence';
	import { guildLabel, paletteLabel, waterPresetLabel } from '$lib/copy';
	import {
		TWIN_GESTURE_COPY,
		TWIN_HALO_SPEC,
		TWIN_ZONE_IDS,
		TWIN_ZONE_SPEC,
		twinEntitySourceCount,
		twinSpritePosition,
		twinZoneSourceCount,
		type TwinZoneId
	} from '$lib/twinAffordance';
	import {
		resolveMaxPixelRatio,
		resolveRenderViewport,
		type RenderViewport
	} from '$lib/renderViewport';
	import {
		createRenderSchedulerState,
		needsRender,
		reduceRenderScheduler,
		shouldAnimate,
		shouldRequestFrame,
		type RenderSchedulerAction,
		type RenderSchedulerState
	} from '$lib/webglLifecycle';

	const SEASON_ICONS = {
		spring: DESIGN_ICONS.seasons.ilkbahar,
		summer: DESIGN_ICONS.seasons.yaz,
		autumn: DESIGN_ICONS.seasons.sonbahar,
		winter: DESIGN_ICONS.seasons.kis
	} as const;

	let {
		bundle,
		grids,
		workshop,
		palettes,
		assembly = null,
		archetypeLabel = '',
		representationLabel = '',
		onEvidence
	}: {
		bundle: TwinBundle;
		grids: DecodedTwinGrids;
		workshop: TwinWorkshopManifest;
		palettes: TwinTerrainPalettes;
		assembly?: TwinAssembly | null;
		archetypeLabel?: string;
		representationLabel?: string;
		onEvidence: (request: DrawerRequest) => void;
	} = $props();

	type RenderMode = 'loading' | 'webgl' | 'fallback' | 'error';
	type WebglLifecycle = 'idle' | 'initializing' | 'live' | 'lost' | 'disposed';

	let canvasEl = $state<HTMLCanvasElement | null>(null);
	let frameEl = $state<HTMLDivElement | null>(null);
	let renderMode = $state<RenderMode>('loading');
	let errorMessage = $state('');
	let presetName = $state('');
	let waterDeltaM = $state(0);
	let cutawayOn = $state(false);
	let cutawayDepthM = $state(0);
	let reducedMotion = $state(false);
	let motionPaused = $state(true);
	let interactionHint = $state('');
	let offscreenPaused = $state(false);
	let contextLost = $state(false);
	let inspectorOpen = $state(true);
	let hoveredId = $state<string | null>(null);
	let selectedId = $state<string | null>(null);
	let hotspotsVisible = $state(true);
	type TwinTooltipTarget = {
		kind: 'entity' | 'zone';
		id: string;
		itemIndex?: number;
		pinned: boolean;
		x: number;
		y: number;
	};
	let tooltipTarget = $state<TwinTooltipTarget | null>(null);
	type TwinHotspotPin = {
		key: string;
		kind: 'entity' | 'zone';
		id: string;
		label: string;
		spritePos: string | null;
		firstIndex: number;
		left: number;
		top: number;
		anchorX: number;
		anchorY: number;
	};
	let hotspotPins = $state<TwinHotspotPin[]>([]);
	let isMobileViewport = $state(false);
	let canvasCursor = $state('grab');
	let hoverRaf = 0;
	let pendingHover: { clientX: number; clientY: number } | null = null;
	let pinsRaf = 0;
	let tooltipClearTimer: ReturnType<typeof setTimeout> | null = null;
	let hoveredZone = $state<TwinZoneId | null>(null);
	let activeZoneState = $state<TwinZoneId | null>(null);
	let haloVisibleState = $state(false);
	let haloSceneCount = $state(0);

	const layout = $derived(computeTwinLayout(bundle, grids));
	const hasBathymetry = $derived(hasTwinBathymetry(bundle));
	const activePresetName = $derived(presetName || defaultPresetName(palettes));
	const preset = $derived(resolvePalettePreset(palettes, activePresetName));
	const optics = $derived(selectWaterOptics(bundle, preset));
	const scenarioBounds = $derived(scenarioSliderBounds(bundle));
	const scenario = $derived(scenarioMetrics(bundle, waterDeltaM));
	const cutawayDepthMax = $derived(Math.round((bundle.bathymetry.max_depth_m ?? 0) * 10) / 10);
	const presetOptions = $derived(
		palettes.available_presets.filter((name) => palettes.presets[name])
	);
	const entityGroups = $derived.by(() => {
		const map = new Map<
			string,
			{ canonicalId: string; guild: string; label: string; count: number; firstIndex: number }
		>();
		bundle.entities.items.forEach((item, index) => {
			const existing = map.get(item.canonical_id);
			const label = workshop.entities.find((entry) => entry.id === item.canonical_id)?.name_tr ?? item.canonical_id;
			if (existing) existing.count += 1;
			else
				map.set(item.canonical_id, {
					canonicalId: item.canonical_id,
					guild: item.guild,
					label,
					count: 1,
					firstIndex: index
				});
		});
		return [...map.values()].sort((a, b) => a.label.localeCompare(b.label, 'tr'));
	});
	const guildSummary = $derived.by(() => {
		const counts = new Map<string, number>();
		for (const item of bundle.entities.items) {
			counts.set(item.guild, (counts.get(item.guild) ?? 0) + 1);
		}
		return [...counts.entries()];
	});
	const waterMeshSummary = $derived(
		`${waterPresetLabel(optics.presetKey)} · opaklık ${optics.opacity.toFixed(2)} · ${optics.chemistryNote}${
			hasBathymetry ? '' : ' · derinlik verisi yok'
		}`
	);
	const workshopById = $derived(
		new Map<string, (typeof workshop.entities)[number]>(
			workshop.entities.map((entry) => [entry.id as string, entry])
		)
	);
	const entityGroupsDetailed = $derived(
		entityGroups.map((group) => {
			const ws = workshopById.get(group.canonicalId);
			return {
				...group,
				ws,
				sub: `${ws ? guildLabel(ws.guild) : group.guild} · ${
					ws?.evidence_policy === 'evidence_gated' ? 'Kanıtlı' : 'Ortam'
				}`,
				spritePos: twinSpritePosition(ws),
				sourceCount: twinEntitySourceCount(bundle, group.canonicalId)
			};
		})
	);
	const layerButtons = $derived(
		TWIN_ZONE_IDS.map((zone) => ({
			zone,
			spec: TWIN_ZONE_SPEC[zone],
			testid:
				zone === 'water_surface'
					? 'twin-open-water'
					: zone === 'terrain_contour'
						? 'twin-open-terrain'
						: zone === 'geological_cutaway'
							? 'twin-open-geology'
							: 'twin-open-bathymetry',
			sub:
				zone === 'water_surface'
					? 'Yüzey alanı ve kimya'
					: zone === 'terrain_contour'
						? 'Kıyı çizgisi ve yükseklik'
						: zone === 'geological_cutaway'
							? 'Tabaka yapısı ve bazalt'
							: hasBathymetry
								? `${Math.round(bundle.bathymetry.max_depth_m ?? 0)} m derinlik`
								: 'Ölçülmüş derinlik yok',
			sourceCount: twinZoneSourceCount(bundle, zone)
		}))
	);
	const tooltipData = $derived.by(() => {
		const target = tooltipTarget;
		if (!target) return null;
		if (target.kind === 'entity') {
			const ws = workshopById.get(target.id);
			const name =
				ws?.name_tr ??
				bundle.entities.items.find((item) => item.canonical_id === target.id)?.canonical_id ??
				target.id;
			return {
				kind: 'entity' as const,
				id: target.id,
				name,
				badge: `${ws ? guildLabel(ws.guild) : 'Varlık'} · ${
					ws?.evidence_policy === 'evidence_gated' ? 'Kanıtlı' : 'Ortam'
				}`,
				sources: `${twinEntitySourceCount(bundle, target.id)} kaynak`,
				spritePos: twinSpritePosition(ws)
			};
		}
		const zone = target.id as TwinZoneId;
		const spec = TWIN_ZONE_SPEC[zone];
		return {
			kind: 'zone' as const,
			id: zone,
			name: spec.label_tr,
			badge: spec.tooltip_badge_tr,
			sources: `${twinZoneSourceCount(bundle, zone)} kaynak`,
			spritePos: null
		};
	});

	const THREE = { mod: null as typeof ThreeTypes | null };

	let scene: ThreeTypes.Scene | null = null;
	let camera: ThreeTypes.OrthographicCamera | null = null;
	let renderer: ThreeTypes.WebGLRenderer | null = null;
	let terrainMesh: ThreeTypes.Mesh | null = null;
	let contourLines: ThreeTypes.LineSegments | null = null;
	let cutawayMesh: ThreeTypes.Mesh | null = null;
	let waterMesh: ThreeTypes.Mesh | null = null;
	let sliceMesh: ThreeTypes.Mesh | null = null;
	let entityGroup: ThreeTypes.Group | null = null;
	let ambientGroup: ThreeTypes.Group | null = null;
	let birdLines: ThreeTypes.LineSegments | null = null;
	let birdGeometry: ThreeTypes.BufferGeometry | null = null;
	let ambientMeshes: Array<{
		mesh: ThreeTypes.InstancedMesh;
		placements: TwinAmbientPlacement[];
		baseMatrices: Float32Array;
	}> = [];
	let evapPoints: ThreeTypes.Points | null = null;
	let evapGeometry: ThreeTypes.BufferGeometry | null = null;
	let evapBase: TwinAmbientPlacement[] = [];
	let birdPlacements: TwinAmbientPlacement[] = [];
	let fog: ThreeTypes.Fog | null = null;
	let offscreenObserver: IntersectionObserver | null = null;
	let entityMeshes: Array<{
		mesh: ThreeTypes.InstancedMesh;
		canonicalId: string;
		itemIndices: number[];
	}> = [];
	let atlasTexture: ThreeTypes.Texture | null = null;
	let atlasMaterials: ThreeTypes.Material[] = [];
	let atlasGeometries: ThreeTypes.BufferGeometry[] = [];
	let sceneMaterials: ThreeTypes.Material[] = [];
	let sceneGeometries: ThreeTypes.BufferGeometry[] = [];
	let pickables: ThreeTypes.Object3D[] = [];
	let haloGroup: ThreeTypes.Group | null = null;
	let haloInner: ThreeTypes.Mesh | null = null;
	let haloOuter: ThreeTypes.Mesh | null = null;
	let haloBaseScale = 1;
	const entityFirstPositions = new Map<string, [number, number, number]>();
	let resizeObserver: ResizeObserver | null = null;
	let mediaQuery: MediaQueryList | null = null;
	let cleanupMedia: (() => void) | null = null;

	let ready = false;
	let destroyed = false;
	let webglLifecycle: WebglLifecycle = 'idle';
	const webglDisposed = (): boolean => destroyed || webglLifecycle === 'disposed';
	let appliedViewportKey = '';
	let rafHandle = 0;
	let renderState: RenderSchedulerState = createRenderSchedulerState({ paused: true });
	let motionTime = 0;
	let lastMotionUpdate = 0;
	let rebuildSeq = 0;
	let lastBuiltBodyId = 0;
	let sceneBuiltId = $state(0);
	let builtScene: {
		bundle: TwinBundle;
		grids: DecodedTwinGrids;
		workshop: TwinWorkshopManifest;
		palettes: TwinTerrainPalettes;
		key: string;
	} | null = null;

	function currentSceneKey(): string {
		return `${activePresetName}|${assembly?.weather.sky_hex ?? ''}|${assembly?.season ?? ''}|${assembly?.ambient_count ?? ''}`;
	}
	const cameraState = {
		yawDeg: TWIN_CAMERA_YAW_DEG,
		pitchDeg: TWIN_CAMERA_PITCH_DEG,
		zoom: 1,
		targetX: 0,
		targetZ: 0
	};
	let cameraTelemetry = $state({
		yawDeg: TWIN_CAMERA_YAW_DEG,
		pitchDeg: TWIN_CAMERA_PITCH_DEG,
		zoom: 1,
		targetX: 0,
		targetZ: 0
	});
	const pointerState = {
		active: false,
		moved: false,
		downX: 0,
		downY: 0,
		lastX: 0,
		lastY: 0,
		orbit: false
	};

	function effectiveWaterDeltaM(): number {
		return hasBathymetry ? waterDeltaM : 0;
	}

	function applySchedulerAction(action: RenderSchedulerAction): void {
		renderState = reduceRenderScheduler(renderState, action);
	}

	function syncRenderFrame(): void {
		if (
			destroyed ||
			contextLost ||
			renderMode !== 'webgl' ||
			webglLifecycle !== 'live' ||
			!shouldRequestFrame(renderState)
		) {
			if (rafHandle) {
				cancelAnimationFrame(rafHandle);
				rafHandle = 0;
			}
			return;
		}
		if (rafHandle) return;
		rafHandle = requestAnimationFrame(frameTick);
		applySchedulerAction({ type: 'schedule' });
	}

	function scheduleRender(): void {
		applySchedulerAction({ type: 'request' });
		syncRenderFrame();
	}

	function renderFrame(): void {
		if (!renderer || !scene || !camera || contextLost) return;
		renderer.render(scene, camera);
	}

	function updateMotionFrame(time: number): void {
		motionTime = time;
		if (waterMesh) {
			const material = waterMesh.material as ThreeTypes.MeshPhongMaterial;
			const base = optics.opacity;
			const hoverDelta = hoveredZone === 'water_surface' ? 0.08 : 0;
			material.opacity = clamp(base + hoverDelta + Math.sin(time / 1600) * 0.035, 0.25, 0.98);
		}
		updateAmbientMotion(time / 1000);
		updateHaloPulse(time / 1000);
	}

	function frameTick(time: number): void {
		rafHandle = 0;
		if (destroyed || contextLost || renderMode !== 'webgl' || webglLifecycle !== 'live') {
			return;
		}
		const animate = shouldAnimate(renderState);
		let motionUpdated = false;
		if (animate && time - lastMotionUpdate >= 33) {
			lastMotionUpdate = time;
			motionUpdated = true;
			updateMotionFrame(time);
		}
		const draw = needsRender(renderState) || (animate && motionUpdated);
		if (draw) {
			applySchedulerAction({ type: 'frame' });
			renderFrame();
		}
		if (shouldAnimate(renderState)) {
			rafHandle = requestAnimationFrame(frameTick);
			applySchedulerAction({ type: 'schedule' });
		}
	}

	function applyRendererViewport(viewport: RenderViewport): void {
		if (!renderer) return;
		const key = `${viewport.pixelRatio}:${viewport.pixelWidth}:${viewport.pixelHeight}`;
		if (key === appliedViewportKey) return;
		if (renderer.getPixelRatio() !== viewport.pixelRatio) {
			renderer.setPixelRatio(viewport.pixelRatio);
		}
		// updateStyle=false keeps the CSS box (100% of the frame), while the
		// backing store and gl.viewport are derived from the same integer pixels.
		renderer.setSize(viewport.renderWidth, viewport.renderHeight, false);
		appliedViewportKey = key;
	}

	function sceneMaxPixelRatio(): number {
		return resolveMaxPixelRatio({
			devicePixelRatio: window.devicePixelRatio || 1,
			viewportWidth: window.innerWidth,
			coarsePointer:
				typeof window.matchMedia === 'function' &&
				window.matchMedia('(pointer: coarse)').matches,
			desktopMax: TWIN_MAX_DPR
		});
	}

	function updateCameraAspect(): void {
		if (!camera || !renderer || !canvasEl || !THREE.mod) return;
		const viewport = resolveRenderViewport(
			Math.max(1, canvasEl.clientWidth),
			Math.max(1, canvasEl.clientHeight),
			window.devicePixelRatio || 1,
			sceneMaxPixelRatio()
		);
		const aspect = viewport.cssWidth / viewport.cssHeight;
		const fitWidth = Math.max(layout.sceneWidth, layout.sceneHeight) * 1.38;
		let fitHeight = fitWidth / aspect;
		if (fitHeight < 92) fitHeight = 92;
		const frustumHeight = fitHeight / cameraState.zoom;
		const frustumWidth = frustumHeight * aspect;
		camera.left = -frustumWidth / 2;
		camera.right = frustumWidth / 2;
		camera.top = frustumHeight / 2;
		camera.bottom = -frustumHeight / 2;
		camera.updateProjectionMatrix();
		applyRendererViewport(viewport);
		positionCamera();
	}

	function positionCamera(): void {
		if (!camera || !THREE.mod) return;
		const yaw = (cameraState.yawDeg * Math.PI) / 180;
		const pitch = (cameraState.pitchDeg * Math.PI) / 180;
		const distance = TWIN_CAMERA_DISTANCE;
		const dirX = Math.sin(yaw) * Math.cos(pitch);
		const dirY = Math.sin(pitch);
		const dirZ = Math.cos(yaw) * Math.cos(pitch);
		camera.position.set(
			cameraState.targetX + dirX * distance,
			dirY * distance,
			cameraState.targetZ + dirZ * distance
		);
		camera.up.set(0, 1, 0);
		camera.lookAt(cameraState.targetX, 0, cameraState.targetZ);
		camera.updateMatrixWorld();
		cameraTelemetry = {
			yawDeg: cameraState.yawDeg,
			pitchDeg: cameraState.pitchDeg,
			zoom: cameraState.zoom,
			targetX: cameraState.targetX,
			targetZ: cameraState.targetZ
		};
		updateHotspotPins();
		scheduleRender();
	}

	function clampCamera(): void {
		const boundX = layout.sceneWidth * 0.34;
		const boundZ = layout.sceneHeight * 0.34;
		cameraState.targetX = clamp(cameraState.targetX, -boundX, boundX);
		cameraState.targetZ = clamp(cameraState.targetZ, -boundZ, boundZ);
		cameraState.zoom = clamp(cameraState.zoom, TWIN_MIN_ZOOM, TWIN_MAX_ZOOM);
		cameraState.yawDeg = clamp(cameraState.yawDeg, TWIN_MIN_YAW_DEG, TWIN_MAX_YAW_DEG);
		cameraState.pitchDeg = clamp(cameraState.pitchDeg, TWIN_MIN_PITCH_DEG, TWIN_MAX_PITCH_DEG);
	}

	function resetCamera(): void {
		cameraState.yawDeg = TWIN_CAMERA_YAW_DEG;
		cameraState.pitchDeg = TWIN_CAMERA_PITCH_DEG;
		cameraState.zoom = 1;
		cameraState.targetX = 0;
		cameraState.targetZ = 0;
		updateCameraAspect();
		updateEntityDynamic();
		scheduleRender();
	}

	type TwinPickTarget =
		| { kind: 'entity'; id: string; itemIndex: number }
		| { kind: 'zone'; id: TwinZoneId };

	function zoneEvidenceRequest(zone: TwinZoneId): DrawerRequest {
		if (zone === 'water_surface') return buildWaterRequest(bundle);
		if (zone === 'terrain_contour') return buildTerrainRequest(bundle);
		if (zone === 'geological_cutaway') return buildGeologyRequest(bundle);
		return buildBathymetryRequest(bundle);
	}

	function pickAt(clientX: number, clientY: number): TwinPickTarget | null {
		if (!renderer || !camera || !canvasEl || !THREE.mod || renderMode !== 'webgl') return null;
		const rect = canvasEl.getBoundingClientRect();
		if (rect.width <= 0 || rect.height <= 0) return null;
		const ndc = new THREE.mod.Vector2(
			((clientX - rect.left) / rect.width) * 2 - 1,
			-((clientY - rect.top) / rect.height) * 2 + 1
		);
		const raycaster = new THREE.mod.Raycaster();
		raycaster.setFromCamera(ndc, camera);
		const hits = raycaster.intersectObjects(pickables, true);
		for (const hit of hits) {
			const object = hit.object as ThreeTypes.Object3D;
			const data = object.userData as {
				kind?: string;
				itemIndices?: number[];
				canonicalId?: string;
			};
			if (data.kind === 'entity' && data.itemIndices && hit.instanceId != null) {
				const index = data.itemIndices[hit.instanceId];
				const item = index != null ? bundle.entities.items[index] : undefined;
				if (item) return { kind: 'entity', id: item.canonical_id, itemIndex: index };
				continue;
			}
			if (data.kind === 'slice') return { kind: 'zone', id: 'bathymetry_slice' };
			if (data.kind === 'cutaway') return { kind: 'zone', id: 'geological_cutaway' };
			if (data.kind === 'water') return { kind: 'zone', id: 'water_surface' };
			if (data.kind === 'terrain') {
				const point = hit.point;
				const col = Math.floor((point.x / layout.sceneWidth + 0.5) * layout.width);
				const row = Math.floor((point.z / layout.sceneHeight + 0.5) * layout.height);
				const idx =
					clamp(row, 0, grids.height - 1) * grids.width + clamp(col, 0, grids.width - 1);
				return { kind: 'zone', id: grids.shoreMask[idx] > 0 ? 'water_surface' : 'terrain_contour' };
			}
		}
		return null;
	}

	function setCanvasCursor(value: 'grab' | 'pointer' | 'grabbing'): void {
		canvasCursor = value;
		if (canvasEl) canvasEl.style.cursor = value;
	}

	function applyAffordanceHighlight(): void {
		const activeZone =
			hoveredId && (TWIN_ZONE_IDS as readonly string[]).includes(hoveredId)
				? (hoveredId as TwinZoneId)
				: selectedId && (TWIN_ZONE_IDS as readonly string[]).includes(selectedId)
					? (selectedId as TwinZoneId)
					: null;
		hoveredZone = activeZone;
		activeZoneState = activeZone;
		if (!THREE.mod) {
			haloVisibleState = false;
			return;
		}
		const themeDark =
			typeof document !== 'undefined' &&
			document.documentElement.getAttribute('data-theme') === 'deep-sapphire';
		const tintFor = (zone: TwinZoneId): string => {
			const spec = TWIN_ZONE_SPEC[zone];
			return themeDark ? spec.hover_tint_dark : spec.hover_tint_light;
		};
		if (waterMesh) {
			const mat = waterMesh.material as ThreeTypes.MeshPhongMaterial;
			const baseEmissive = preset.water_optical_presets[optics.presetKey]?.mid.hex ?? '#288d9b';
			const active = activeZone === 'water_surface';
			mat.emissive.set(
				active ? tintFor('water_surface') : baseEmissive
			);
			mat.emissiveIntensity = active
				? TWIN_ZONE_SPEC.water_surface.emissive_intensity_hover
				: 0.22;
		}
		if (terrainMesh) {
			const mat = terrainMesh.material as ThreeTypes.MeshLambertMaterial;
			const active = activeZone === 'terrain_contour';
			mat.emissive.set(active ? tintFor('terrain_contour') : '#000000');
			mat.emissiveIntensity = active
				? TWIN_ZONE_SPEC.terrain_contour.emissive_intensity_hover
				: 1;
		}
		if (contourLines) {
			const mat = contourLines.material as ThreeTypes.LineBasicMaterial;
			mat.opacity = activeZone === 'terrain_contour' ? 0.92 : 1;
		}
		if (cutawayMesh) {
			const mat = cutawayMesh.material as ThreeTypes.MeshLambertMaterial;
			const active = activeZone === 'geological_cutaway';
			mat.emissive.set(active ? tintFor('geological_cutaway') : '#0b1c24');
			mat.emissiveIntensity = active
				? TWIN_ZONE_SPEC.geological_cutaway.emissive_intensity_hover
				: 0.25;
		}
		if (sliceMesh) {
			const mat = sliceMesh.material as ThreeTypes.MeshBasicMaterial;
			mat.opacity = activeZone === 'bathymetry_slice' ? 0.72 : 0.36;
		}
		updateEntityHalo();
		scheduleRender();
	}

	function activeEntityId(): string | null {
		const candidate = hoveredId ?? selectedId;
		if (!candidate) return null;
		if ((TWIN_ZONE_IDS as readonly string[]).includes(candidate)) return null;
		return workshopById.has(candidate) ? candidate : null;
	}

	function ensureHalo(): void {
		if (haloGroup || !THREE.mod || !scene) return;
		const mod = THREE.mod;
		haloGroup = new mod.Group();
		const innerMat = new mod.MeshBasicMaterial({
			color: new mod.Color(TWIN_HALO_SPEC.inner_color),
			transparent: true,
			opacity: 0.82,
			side: mod.DoubleSide,
			depthWrite: false
		});
		const outerMat = new mod.MeshBasicMaterial({
			color: new mod.Color(TWIN_HALO_SPEC.outer_color),
			transparent: true,
			opacity: 0.7,
			side: mod.DoubleSide,
			depthWrite: false,
			depthTest: false
		});
		const innerGeo = new mod.RingGeometry(0.8, 0.92, 40);
		const outerGeo = new mod.RingGeometry(1.0, 1.06, 40);
		sceneGeometries.push(innerGeo, outerGeo);
		sceneMaterials.push(innerMat, outerMat);
		haloInner = new mod.Mesh(innerGeo, innerMat);
		haloOuter = new mod.Mesh(outerGeo, outerMat);
		haloInner.rotation.x = -Math.PI / 2;
		haloOuter.rotation.x = -Math.PI / 2;
		haloGroup.add(haloInner, haloOuter);
		haloGroup.visible = false;
		haloGroup.renderOrder = 9;
		haloGroup.userData = { kind: 'affordance-halo' };
		scene.add(haloGroup);
		haloSceneCount = scene.children.filter(
			(child) => (child.userData as { kind?: string } | undefined)?.kind === 'affordance-halo'
		).length;
		haloBaseScale = Math.max(1, layout.sceneWidth * 0.045);
	}

	function updateEntityHalo(): void {
		ensureHalo();
		if (!haloGroup) {
			haloVisibleState = false;
			return;
		}
		const id = activeEntityId();
		const position = id ? entityFirstPositions.get(id) : undefined;
		if (!id || !position) {
			haloGroup.visible = false;
			haloVisibleState = false;
			return;
		}
		haloGroup.visible = true;
		haloVisibleState = true;
		haloGroup.position.set(position[0], position[1] + haloBaseScale * 0.15, position[2]);
		haloGroup.scale.setScalar(
			reducedMotion
				? TWIN_HALO_SPEC.reduced_motion_static_scale
				: TWIN_HALO_SPEC.pulse_scale_min
		);
		if (haloInner) (haloInner.material as ThreeTypes.MeshBasicMaterial).opacity = reducedMotion ? TWIN_HALO_SPEC.reduced_motion_static_opacity : 0.74;
		if (haloOuter) (haloOuter.material as ThreeTypes.MeshBasicMaterial).opacity = reducedMotion ? TWIN_HALO_SPEC.reduced_motion_static_opacity : 0.56;
	}

	function updateHaloPulse(timeSeconds: number): void {
		if (!haloGroup || !haloGroup.visible) return;
		if (reducedMotion) {
			haloGroup.scale.setScalar(TWIN_HALO_SPEC.reduced_motion_static_scale);
			if (haloInner) (haloInner.material as ThreeTypes.MeshBasicMaterial).opacity = TWIN_HALO_SPEC.reduced_motion_static_opacity;
			if (haloOuter) (haloOuter.material as ThreeTypes.MeshBasicMaterial).opacity = TWIN_HALO_SPEC.reduced_motion_static_opacity;
			return;
		}
		const waves = (timeSeconds * 1000) / TWIN_HALO_SPEC.pulse_period_ms;
		const pulse = 0.5 + 0.5 * Math.sin(waves * Math.PI * 2);
		const scale =
			TWIN_HALO_SPEC.pulse_scale_min +
			(TWIN_HALO_SPEC.pulse_scale_max - TWIN_HALO_SPEC.pulse_scale_min) * pulse;
		const opacity =
			TWIN_HALO_SPEC.opacity_min +
			(TWIN_HALO_SPEC.opacity_max - TWIN_HALO_SPEC.opacity_min) * pulse;
		haloGroup.scale.setScalar(scale);
		if (haloInner) (haloInner.material as ThreeTypes.MeshBasicMaterial).opacity = opacity;
		if (haloOuter) (haloOuter.material as ThreeTypes.MeshBasicMaterial).opacity = opacity * 0.86;
	}

	function setHoveredId(id: string | null): void {
		if (hoveredId !== id) hoveredId = id;
		applyAffordanceHighlight();
	}

	function clearHovered(id: string): void {
		if (hoveredId === id) setHoveredId(null);
	}

	function clearHoveredZone(zone: TwinZoneId): void {
		if (hoveredId === zone) setHoveredId(null);
	}

	function selectTarget(target: TwinPickTarget | { kind: 'zone'; id: TwinZoneId }): void {
		selectedId = target.id;
		setHoveredId(target.id);
	}

	function firstIndexForEntity(id: string): number {
		return bundle.entities.items.findIndex((item) => item.canonical_id === id);
	}

	function openTarget(target: TwinPickTarget): void {
		if (target.kind === 'entity') openEntityAt(target.itemIndex);
		else onEvidence(zoneEvidenceRequest(target.id));
	}

	function tooltipPositionFor(clientX: number, clientY: number): { x: number; y: number } {
		if (typeof window === 'undefined') return { x: clientX, y: clientY };
		const width = 266;
		const height = 148;
		const x = Math.max(12, Math.min(window.innerWidth - width - 12, clientX + 16));
		const y = Math.max(12, Math.min(window.innerHeight - height - 12, clientY + 16));
		return { x, y };
	}

	function showTooltipFor(
		target: TwinPickTarget,
		clientX: number,
		clientY: number,
		pinned: boolean
	): void {
		if (tooltipClearTimer) {
			clearTimeout(tooltipClearTimer);
			tooltipClearTimer = null;
		}
		const next = tooltipPositionFor(clientX, clientY);
		tooltipTarget = {
			kind: target.kind,
			id: target.id,
			itemIndex: target.kind === 'entity' ? target.itemIndex : undefined,
			pinned,
			x: next.x,
			y: next.y
		};
	}

	function hideTooltip(force = true): void {
		if (tooltipClearTimer) {
			clearTimeout(tooltipClearTimer);
			tooltipClearTimer = null;
		}
		if (!force && tooltipTarget?.pinned) return;
		tooltipTarget = null;
	}

	function scheduleTooltipHide(): void {
		if (tooltipTarget?.pinned) return;
		if (tooltipClearTimer) clearTimeout(tooltipClearTimer);
		tooltipClearTimer = setTimeout(() => {
			tooltipClearTimer = null;
			if (!tooltipTarget?.pinned) tooltipTarget = null;
		}, 90);
	}

	function openTooltipTarget(): void {
		const target = tooltipTarget;
		if (!target) return;
		if (target.kind === 'entity') {
			const index =
				target.itemIndex ?? bundle.entities.items.findIndex((item) => item.canonical_id === target.id);
			if (index >= 0) openEntityAt(index);
		} else {
			onEvidence(zoneEvidenceRequest(target.id as TwinZoneId));
		}
	}

	function toggleHotspots(): void {
		hotspotsVisible = !hotspotsVisible;
	}

	function handleHoverPick(clientX: number, clientY: number): void {
		if (renderMode !== 'webgl' || pointerState.active || pointerState.moved) return;
		const target = pickAt(clientX, clientY);
		if (!target) {
			setCanvasCursor('grab');
			setHoveredId(null);
			if (!tooltipTarget?.pinned) hideTooltip(true);
			return;
		}
		setCanvasCursor('pointer');
		setHoveredId(target.id);
		showTooltipFor(target, clientX, clientY, false);
	}

	function scheduleHoverRaycast(clientX: number, clientY: number): void {
		pendingHover = { clientX, clientY };
		if (hoverRaf) return;
		hoverRaf = requestAnimationFrame(() => {
			hoverRaf = 0;
			const pending = pendingHover;
			pendingHover = null;
			if (pending) handleHoverPick(pending.clientX, pending.clientY);
		});
	}

	function clearHoverState(): void {
		setHoveredId(null);
		if (!pointerState.active) setCanvasCursor('grab');
		scheduleTooltipHide();
	}

	function updateHotspotPins(): void {
		if (pinsRaf) return;
		pinsRaf = requestAnimationFrame(() => {
			pinsRaf = 0;
			if (!camera || !canvasEl || !THREE.mod || renderMode !== 'webgl') {
				hotspotPins = [];
				return;
			}
			const mod = THREE.mod;
			const rect = canvasEl.getBoundingClientRect();
			if (rect.width <= 0 || rect.height <= 0) {
				hotspotPins = [];
				return;
			}
			const mobile = typeof window !== 'undefined' && window.innerWidth <= 768;
			isMobileViewport = mobile;
			const maxPins = mobile ? 3 : 4;
			const safeLeft = mobile ? 10 : 430;
			const safeRight = mobile ? window.innerWidth - 10 : window.innerWidth - 360;
			const safeTop = mobile ? Math.max(70, rect.top + 8) : 90;
			const safeBottom = mobile
				? Math.min(rect.bottom - 8, window.innerHeight - 110)
				: window.innerHeight - 170;
			const project = (x: number, y: number, z: number): { x: number; y: number } | null => {
				const v = new mod.Vector3(x, y, z).project(camera as ThreeTypes.Camera);
				if (!Number.isFinite(v.x) || !Number.isFinite(v.y) || v.z > 1) return null;
				const sx = (v.x * 0.5 + 0.5) * rect.width + rect.left;
				const sy = (-v.y * 0.5 + 0.5) * rect.height + rect.top;
				if (sx < safeLeft || sx > safeRight || sy < safeTop || sy > safeBottom) {
					return null;
				}
				return { x: sx, y: sy };
			};
			const placed: TwinHotspotPin[] = [];
			const pinLeftFor = (anchorX: number): number =>
				Math.max(safeLeft, Math.min(safeRight - 186, anchorX - 72));
			const pinTopFor = (anchorY: number): number =>
				Math.max(safeTop, Math.min(safeBottom - 50, anchorY - 74));
			const overlaps = (left: number, top: number): boolean => {
				const w = 178;
				const h = 46;
				return placed.some(
					(pin) =>
						!(
							left + w <= pin.left ||
							left >= pin.left + w ||
							top + h <= pin.top ||
							top >= pin.top + h
						)
				);
			};
			const entityCandidates = [...entityGroupsDetailed]
				.filter((group) => (group.ws?.evidence_policy === 'evidence_gated' ? true : true))
				.sort((a, b) => {
					const ga = a.ws?.evidence_policy === 'evidence_gated' ? 1 : 0;
					const gb = b.ws?.evidence_policy === 'evidence_gated' ? 1 : 0;
					if (gb !== ga) return gb - ga;
					if (b.count !== a.count) return b.count - a.count;
					return a.canonicalId.localeCompare(b.canonicalId);
				});
			for (const group of entityCandidates) {
				if (placed.length >= maxPins) break;
				const position = entityFirstPositions.get(group.canonicalId);
				if (!position) continue;
				const anchor = project(position[0], position[1] + haloBaseScale * 0.35, position[2]);
				if (!anchor) continue;
				const left = pinLeftFor(anchor.x);
				const top = pinTopFor(anchor.y);
				if (overlaps(left, top)) continue;
				placed.push({
					key: `entity:${group.canonicalId}`,
					kind: 'entity',
					id: group.canonicalId,
					label: group.label,
					spritePos: group.spritePos,
					firstIndex: group.firstIndex,
					left,
					top,
					anchorX: anchor.x,
					anchorY: anchor.y
				});
			}
			if (placed.length < maxPins) {
				const zoneAnchors: Array<{ zone: TwinZoneId; x: number; y: number; z: number }> = [
					{ zone: 'water_surface', x: 0, y: 0, z: 0 },
					{
						zone: 'terrain_contour',
						x: layout.sceneWidth * 0.3,
						y: layout.reliefAboveWaterM * layout.verticalScale * 0.25,
						z: layout.sceneHeight * 0.28
					},
					{
						zone: 'geological_cutaway',
						x: -layout.sceneWidth * 0.36,
						y: layout.baseY * 0.55,
						z: layout.sceneHeight * 0.16
					},
					{
						zone: 'bathymetry_slice',
						x: 0,
						y: -layout.maxDepthM * layout.verticalScale * 0.45,
						z: 0
					}
				];
				for (const candidate of zoneAnchors) {
					if (placed.length >= maxPins) break;
					const anchor = project(candidate.x, candidate.y, candidate.z);
					if (!anchor) continue;
					const left = pinLeftFor(anchor.x);
					const top = pinTopFor(anchor.y);
					if (overlaps(left, top)) continue;
					placed.push({
						key: `zone:${candidate.zone}`,
						kind: 'zone',
						id: candidate.zone,
						label: TWIN_ZONE_SPEC[candidate.zone].label_tr,
						spritePos: null,
						firstIndex: -1,
						left,
						top,
						anchorX: anchor.x,
						anchorY: anchor.y
					});
				}
			}
			hotspotPins = placed;
		});
	}

	function togglePinTarget(pin: TwinHotspotPin): void {
		const target: TwinPickTarget =
			pin.kind === 'entity'
				? { kind: 'entity', id: pin.id, itemIndex: pin.firstIndex }
				: { kind: 'zone', id: pin.id as TwinZoneId };
		selectTarget(target);
		openTarget(target);
	}

	function activatePinHover(pin: TwinHotspotPin): void {
		setHoveredId(pin.id);
	}

	function layerButtonRequest(zone: TwinZoneId): DrawerRequest {
		return zoneEvidenceRequest(zone);
	}

	function updateCameraAndBillboards(): void {
		clampCamera();
		updateCameraAspect();
		updateEntityDynamic();
		scheduleRender();
	}

	function disposeSceneObjects(): void {
		if (haloGroup) {
			scene?.remove(haloGroup);
			haloGroup = null;
			haloInner = null;
			haloOuter = null;
		}
		haloSceneCount = 0;
		haloVisibleState = false;
		for (const entry of entityMeshes) entry.mesh.dispose();
		for (const entry of ambientMeshes) entry.mesh.dispose();
		scene?.traverse((object) => {
			const mesh = object as ThreeTypes.Mesh;
			if (mesh.geometry) mesh.geometry.dispose();
		});
		for (const material of [...sceneMaterials, ...atlasMaterials]) material.dispose();
		for (const geometry of [...sceneGeometries, ...atlasGeometries]) geometry.dispose();
		sceneMaterials = [];
		atlasMaterials = [];
		sceneGeometries = [];
		atlasGeometries = [];
		entityMeshes = [];
		terrainMesh = null;
		contourLines = null;
		cutawayMesh = null;
		waterMesh = null;
		sliceMesh = null;
		entityGroup = null;
		ambientGroup = null;
		ambientMeshes = [];
		birdLines = null;
		birdGeometry = null;
		evapPoints = null;
		evapGeometry = null;
		fog = null;
		pickables = [];
		haloGroup = null;
		haloInner = null;
		haloOuter = null;
		entityFirstPositions.clear();
	}

	function buildGeometryFromBuffers(
		buffers: { positions: Float32Array; colors?: Float32Array; indices?: Uint32Array },
		withColor: boolean
	): ThreeTypes.BufferGeometry {
		const mod = THREE.mod;
		if (!mod) throw new Error('three is not loaded');
		const geometry = new mod.BufferGeometry();
		geometry.setAttribute('position', new mod.BufferAttribute(buffers.positions, 3));
		if (withColor && buffers.colors) {
			geometry.setAttribute('color', new mod.BufferAttribute(buffers.colors, 4));
		}
		if (buffers.indices) geometry.setIndex(new mod.BufferAttribute(buffers.indices, 1));
		if (!buffers.indices) geometry.computeVertexNormals();
		else geometry.computeVertexNormals();
		return geometry;
	}

	function spriteGeometry(
		workshopEntity: TwinWorkshopManifest['entities'][number]
	): ThreeTypes.BufferGeometry {
		const mod = THREE.mod;
		if (!mod) throw new Error('three is not loaded');
		const { uv_rect: uv, anchor } = workshopEntity;
		const left = -anchor.x;
		const right = 1 - anchor.x;
		const bottom = -(1 - anchor.y);
		const top = anchor.y;
		const geometry = new mod.BufferGeometry();
		geometry.setAttribute(
			'position',
			new mod.Float32BufferAttribute(
				[left, bottom, 0, right, bottom, 0, right, top, 0, left, top, 0],
				3
			)
		);
		geometry.setAttribute(
			'uv',
			new mod.Float32BufferAttribute(
				[uv.u0, uv.v1, uv.u1, uv.v1, uv.u1, uv.v0, uv.u0, uv.v0],
				2
			)
		);
		geometry.setIndex([0, 1, 2, 0, 2, 3]);
		geometry.computeVertexNormals();
		return geometry;
	}

	function standInAtlas(): HTMLCanvasElement {
		const canvas = document.createElement('canvas');
		canvas.width = workshop.atlas.width;
		canvas.height = workshop.atlas.height;
		const ctx = canvas.getContext('2d');
		if (!ctx) throw new Error('2D atlas fallback canvas unavailable');
		const guildColors: Record<string, string> = {
			flora_shore: '#2f7d63',
			geology_landform: '#8fa2a2',
			aquatic_benthic: '#58bec0',
			fauna_underwater: '#d9a066',
			fauna_birds_riparian: '#f4d8a2',
			climate_atmosphere: '#7e96a3'
		};
		for (const entity of workshop.entities) {
			const { x, y, w, h } = entity.sprite_rect;
			const color = guildColors[entity.guild] ?? '#bfe0dc';
			ctx.save();
			ctx.translate(x + w / 2, y + h * 0.62);
			ctx.fillStyle = color;
			ctx.strokeStyle = '#06171c';
			ctx.lineWidth = 10;
			if (entity.evidence_policy === 'evidence_gated') {
				ctx.beginPath();
				ctx.moveTo(0, -h * 0.28);
				ctx.lineTo(w * 0.32, h * 0.24);
				ctx.lineTo(-w * 0.32, h * 0.24);
				ctx.closePath();
			} else if (entity.guild === 'geology_landform') {
				ctx.beginPath();
				ctx.rect(-w * 0.32, -h * 0.22, w * 0.64, h * 0.46);
			} else if (entity.guild === 'aquatic_benthic') {
				ctx.beginPath();
				ctx.ellipse(0, 0, w * 0.34, h * 0.2, 0, 0, Math.PI * 2);
			} else if (entity.guild === 'climate_atmosphere') {
				ctx.beginPath();
				ctx.ellipse(0, 0, w * 0.36, h * 0.14, 0, 0, Math.PI * 2);
			} else {
				ctx.beginPath();
				ctx.arc(0, -h * 0.1, w * 0.26, 0, Math.PI * 2);
				ctx.rect(-w * 0.06, h * 0.02, w * 0.12, h * 0.3);
			}
			ctx.fill();
			ctx.stroke();
			ctx.restore();
		}
		return canvas;
	}

	async function loadAtlasTexture(): Promise<ThreeTypes.Texture> {
		const mod = THREE.mod;
		if (!mod) throw new Error('three is not loaded');
		try {
			const texture = await new mod.TextureLoader().loadAsync(
				`/entity-workshop/${workshop.atlas.file}`
			);
			texture.flipY = false;
			texture.colorSpace = mod.SRGBColorSpace;
			texture.minFilter = mod.LinearMipmapLinearFilter;
			texture.magFilter = mod.LinearFilter;
			texture.generateMipmaps = true;
			texture.needsUpdate = true;
			return texture;
		} catch {
			const texture = new mod.CanvasTexture(standInAtlas());
			texture.flipY = false;
			texture.colorSpace = mod.SRGBColorSpace;
			texture.needsUpdate = true;
			return texture;
		}
	}

	function weatherTint(): {
		snowRimIntensity: number;
		snowColor?: [number, number, number];
		tint?: [number, number, number];
		tintStrength?: number;
	} {
		const weather = assembly?.weather;
		if (!weather) return { snowRimIntensity: 0 };
		const hexRgb = (hex: string): [number, number, number] => {
			const n = Number.parseInt(hex.replace('#', ''), 16);
			return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
		};
		const seasonTint: Record<string, [number, number, number]> = {
			spring: [126, 196, 148],
			summer: [142, 196, 128],
			autumn: [206, 152, 92],
			winter: [214, 229, 236]
		};
		return {
			snowRimIntensity: weather.snow_rim_intensity,
			tint: seasonTint[weather.season] ?? [140, 180, 160],
			tintStrength: weather.season === 'winter' ? 0.12 : 0.08,
			snowColor: hexRgb(weather.fog_hex)
		};
	}

	function applyAtmosphere(): void {
		if (!THREE.mod || !renderer || !scene) return;
		const mod = THREE.mod;
		const weather = assembly?.weather;
		// Transparent clear lets the Liquid Glass underwater backdrop show
		// through; an opaque clear slab was half of the milky washout (#132).
		renderer.setClearColor(TWIN_CLEAR_COLOR, TWIN_CLEAR_ALPHA);
		if (weather) {
			const range = twinFogRange(TWIN_CAMERA_DISTANCE, weather.fog_density);
			if (!fog) {
				fog = new mod.Fog(new mod.Color(weather.fog_hex), range.near, range.far);
				scene.fog = fog;
			} else {
				fog.color.set(weather.fog_hex);
				fog.near = range.near;
				fog.far = range.far;
			}
		} else if (scene.fog) {
			scene.fog = null;
		}
	}

	function buildAmbient(): void {
		if (!scene || !THREE.mod || !ambientGroup) return;
		const mod = THREE.mod;
		const nowAssembly = assembly;
		if (!nowAssembly) return;
		const weather = nowAssembly.weather;
		const seasonColors: Record<string, Record<string, string>> = {
			spring: {
				flora: '#4f9a63',
				flora2: '#79b56c',
				stone: '#7d8c90',
				stone2: '#5f6d72',
				benthic: '#2f8d88',
				bird: '#f2e7c6',
				evap: '#c9eef2'
			},
			summer: {
				flora: '#3d8a4a',
				flora2: '#6fae54',
				stone: '#8b988f',
				stone2: '#69756f',
				benthic: '#2a8f8f',
				bird: '#fff3d4',
				evap: '#d9f4f6'
			},
			autumn: {
				flora: '#a8743d',
				flora2: '#c08e48',
				stone: '#8a857a',
				stone2: '#6b665e',
				benthic: '#2d7f7c',
				bird: '#f4d8a2',
				evap: '#cfe3e2'
			},
			winter: {
				flora: '#6f8b84',
				flora2: '#9bb2ac',
				stone: '#a8b6ba',
				stone2: '#7f8d92',
				benthic: '#3b7f86',
				bird: '#eef3f5',
				evap: '#e4f0f4'
			}
		};
		const colors = seasonColors[weather.season] ?? seasonColors.spring;
		const geometric = nowAssembly.ambient.filter(
			(placement) => placement.piece !== 'ambient_underwater_drift' && placement.piece !== 'ambient_fish_silhouette' && placement.piece !== 'ambient_evaporation'
		);
		const dynamicWater = nowAssembly.ambient.filter(
			(placement) => placement.piece === 'ambient_underwater_drift' || placement.piece === 'ambient_fish_silhouette'
		);
		const placeInstances = (
			placements: TwinAmbientPlacement[],
			geometryFactory: () => ThreeTypes.BufferGeometry,
			color: string,
			transparent = false,
			opacity = 1
		): void => {
			if (placements.length === 0 || !ambientGroup) return;
			const geometry = geometryFactory();
			sceneGeometries.push(geometry);
			const material = new mod.MeshLambertMaterial({
				color: new mod.Color(color),
				transparent,
				opacity,
				depthWrite: !transparent,
				flatShading: true
			});
			sceneMaterials.push(material);
			const mesh = new mod.InstancedMesh(geometry, material, placements.length);
			const base = new Float32Array(placements.length * 16);
			const matrix = new mod.Matrix4();
			const position = new mod.Vector3();
			const quaternion = new mod.Quaternion();
			const scale = new mod.Vector3();
			for (let i = 0; i < placements.length; i += 1) {
				const p = placements[i];
				position.set(p.x, p.y, p.z);
				quaternion.setFromAxisAngle(new mod.Vector3(0, 1, 0), p.rotation);
				if (p.piece === 'ambient_shrub') scale.set(p.scale * 0.75, p.scale * 0.85, p.scale * 0.75);
				else if (p.piece === 'ambient_grass_tussock') scale.set(p.scale * 0.7, p.scale * 1.1, p.scale * 0.7);
				else if (p.piece === 'ambient_terrace_scree') scale.set(p.scale * 0.55, p.scale * 0.45, p.scale * 0.55);
				else if (p.piece === 'ambient_benthic_patch') scale.set(p.scale * 1.15, p.scale * 0.18, p.scale * 1.15);
				else if (p.piece === 'ambient_littoral_pebble') scale.set(p.scale * 0.5, p.scale * 0.32, p.scale * 0.5);
				else if (p.piece === 'geo_thermal_vent') scale.set(p.scale * 0.55, p.scale * 1.0, p.scale * 0.55);
				else if (p.piece === 'geo_karst_sinkhole') scale.set(p.scale * 0.75, p.scale * 0.35, p.scale * 0.75);
				else if (p.piece === 'struct_bird_tower') scale.set(p.scale * 0.5, p.scale * 2.2, p.scale * 0.5);
				else if (p.piece === 'struct_hydro_station') scale.set(p.scale * 0.7, p.scale * 0.8, p.scale * 0.7);
				else scale.set(p.scale * 0.6, p.scale * 0.6, p.scale * 0.6);
				matrix.compose(position, quaternion, scale);
				mesh.setMatrixAt(i, matrix);
				matrix.toArray(base, i * 16);
			}
			mesh.instanceMatrix.needsUpdate = true;
			mesh.frustumCulled = false;
			mesh.userData = { kind: 'ambient', evidenced: false };
			ambientGroup.add(mesh);
			ambientMeshes.push({ mesh, placements, baseMatrices: base });
		};
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_shrub'),
			() => new mod.IcosahedronGeometry(0.8, 0),
			colors.flora
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_grass_tussock'),
			() => new mod.ConeGeometry(0.42, 1.5, 4),
			colors.flora2
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_shore_stone' || p.piece === 'ambient_littoral_pebble'),
			() => new mod.DodecahedronGeometry(0.7, 0),
			colors.stone
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_terrace_scree'),
			() => new mod.TetrahedronGeometry(0.55, 0),
			colors.stone2
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_benthic_patch'),
			() => new mod.SphereGeometry(0.6, 6, 4),
			colors.benthic,
			true,
			0.55
		);
		// Atlas v4 Row-7 ambient structures/landforms (warranted by real traits only).
		placeInstances(
			geometric.filter((p) => p.piece === 'geo_thermal_vent'),
			() => new mod.CylinderGeometry(0.32, 0.72, 1.5, 6),
			'#c58f6a'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'geo_karst_sinkhole'),
			() => new mod.CylinderGeometry(0.95, 0.55, 0.35, 8),
			colors.stone
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'struct_bird_tower'),
			() => new mod.BoxGeometry(0.42, 2.1, 0.42),
			'#9a845f'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'struct_hydro_station'),
			() => new mod.BoxGeometry(0.85, 0.75, 0.65),
			'#c9d8d8'
		);
		placeInstances(
			dynamicWater,
			() =>
				new mod.ConeGeometry(
					0.24,
					0.9,
					4
				),
			weather.season === 'winter' ? colors.benthic : colors.bird,
			true,
			0.72
		);
		// Birds: dynamic line segments (calm analytic soaring/wading motion).
		birdPlacements = [...nowAssembly.birds];
		const birdPositions = new Float32Array(birdPlacements.length * 4 * 3);
		birdGeometry = new mod.BufferGeometry();
		birdGeometry.setAttribute('position', new mod.BufferAttribute(birdPositions, 3));
		sceneGeometries.push(birdGeometry);
		const birdMaterial = new mod.LineBasicMaterial({
			color: new mod.Color(colors.bird),
			transparent: true,
			opacity: 0.92
		});
		sceneMaterials.push(birdMaterial);
		birdLines = new mod.LineSegments(birdGeometry, birdMaterial);
		birdLines.frustumCulled = false;
		birdLines.renderOrder = 8;
		birdLines.userData = { kind: 'ambient', evidenced: false };
		ambientGroup.add(birdLines);
		updateBirdGeometry(0);
		// Evaporation / mist points hovering above water cells.
		evapBase = nowAssembly.ambient.filter((p) => p.zone === 'water').slice(0, 10);
		if (evapBase.length > 0 && weather.evaporation > 0.05) {
			const evapPositions = new Float32Array(evapBase.length * 3);
			evapGeometry = new mod.BufferGeometry();
			evapGeometry.setAttribute('position', new mod.BufferAttribute(evapPositions, 3));
			sceneGeometries.push(evapGeometry);
			const evapMaterial = new mod.PointsMaterial({
				color: new mod.Color(colors.evap),
				size: 0.42,
				transparent: true,
				opacity: Math.min(0.75, 0.18 + weather.evaporation * 0.28),
				depthWrite: false,
				sizeAttenuation: true
			});
			sceneMaterials.push(evapMaterial);
			evapPoints = new mod.Points(evapGeometry, evapMaterial);
			evapPoints.frustumCulled = false;
			evapPoints.renderOrder = 7;
			evapPoints.userData = { kind: 'ambient', evidenced: false };
			ambientGroup.add(evapPoints);
			updateEvaporationGeometry(0);
		}
	}

	function updateBirdGeometry(timeSeconds: number): void {
		if (!birdGeometry || birdPlacements.length === 0) return;
		const attr = birdGeometry.getAttribute('position') as ThreeTypes.BufferAttribute;
		const array = attr.array as Float32Array;
		for (let i = 0; i < birdPlacements.length; i += 1) {
			const bird = birdPlacements[i];
			const t = timeSeconds * bird.speed + bird.phase;
			const x = bird.x + Math.sin(t) * bird.amplitude;
			const z = bird.z + Math.cos(t * 0.8) * bird.amplitude * 0.65;
			const y = bird.y + Math.sin(t * 1.3) * bird.amplitude * 0.22;
			const span = 0.75 + bird.scale * 0.75;
			const flap = (bird.flap ?? 0.4) * Math.sin(timeSeconds * bird.speed * 5 + bird.phase);
			const offset = i * 12;
			array[offset] = x - span;
			array[offset + 1] = y + flap * span * 0.6;
			array[offset + 2] = z;
			array[offset + 3] = x;
			array[offset + 4] = y;
			array[offset + 5] = z;
			array[offset + 6] = x;
			array[offset + 7] = y;
			array[offset + 8] = z;
			array[offset + 9] = x + span;
			array[offset + 10] = y + flap * span * 0.6;
			array[offset + 11] = z;
		}
		attr.needsUpdate = true;
	}

	function updateEvaporationGeometry(timeSeconds: number): void {
		if (!evapGeometry || evapBase.length === 0) return;
		const attr = evapGeometry.getAttribute('position') as ThreeTypes.BufferAttribute;
		const array = attr.array as Float32Array;
		const intensity = assembly?.weather.evaporation ?? 0;
		for (let i = 0; i < evapBase.length; i += 1) {
			const base = evapBase[i];
			const cycle = (timeSeconds * 0.18 + base.phase / (Math.PI * 2)) % 1;
			array[i * 3] = base.x + Math.sin(base.phase + timeSeconds * 0.25) * 0.8;
			array[i * 3 + 1] = base.y + 1.6 + cycle * (3.2 + intensity * 2.2);
			array[i * 3 + 2] = base.z + Math.cos(base.phase + timeSeconds * 0.2) * 0.7;
		}
		attr.needsUpdate = true;
	}

	function updateAmbientMotion(timeSeconds: number): void {
		if (!THREE.mod) return;
		updateBirdGeometry(timeSeconds);
		updateEvaporationGeometry(timeSeconds);
		for (const entry of ambientMeshes) {
			const placements = entry.placements;
			if (placements.length === 0) continue;
			const isDynamic = placements.some(
				(p) => p.piece === 'ambient_underwater_drift' || p.piece === 'ambient_fish_silhouette'
			);
			if (!isDynamic) continue;
			const matrix = new THREE.mod.Matrix4();
			for (let i = 0; i < placements.length; i += 1) {
				const p = placements[i];
				const t = timeSeconds * p.speed + p.phase;
				matrix.fromArray(entry.baseMatrices, i * 16);
				const elements = matrix.elements;
				elements[12] += Math.sin(t) * p.amplitude;
				elements[13] += Math.sin(t * 0.7) * p.amplitude * 0.35;
				elements[14] += Math.cos(t * 0.8) * p.amplitude * 0.6;
				entry.mesh.setMatrixAt(i, matrix);
			}
			entry.mesh.instanceMatrix.needsUpdate = true;
		}
	}

	async function buildTwinStaticBuffersChunked(): Promise<
		Pick<TwinSceneBuffers, 'terrain' | 'contours' | 'cutaway'>
	> {
		const snapshotBundle = bundle;
		const snapshotGrids = grids;
		const snapshotLayout = layout;
		const snapshotPreset = preset;
		const snapshotWeather = weatherTint();
		const terrain = buildTerrainBuffers(
			snapshotBundle,
			snapshotGrids,
			snapshotLayout,
			snapshotPreset,
			snapshotWeather
		);
		await yieldToMainThread();
		const contours = await buildContourBuffersAsync(
			snapshotBundle,
			snapshotGrids,
			snapshotLayout,
			snapshotPreset
		);
		await yieldToMainThread();
		const cutaway = buildCutawayBuffers(
			snapshotBundle,
			snapshotGrids,
			snapshotLayout,
			snapshotPreset
		);
		await yieldToMainThread();
		return { terrain, contours, cutaway };
	}

	function applyStaticSceneBuffers(
		buffers: Pick<TwinSceneBuffers, 'terrain' | 'contours' | 'cutaway'>
	): void {
		if (!scene || !THREE.mod) return;
		const mod = THREE.mod;
		const terrainGeometry = buildGeometryFromBuffers(buffers.terrain, true);
		sceneGeometries.push(terrainGeometry);
		const terrainMaterial = new mod.MeshLambertMaterial({
			vertexColors: true,
			side: mod.FrontSide
		});
		sceneMaterials.push(terrainMaterial);
		terrainMesh = new mod.Mesh(terrainGeometry, terrainMaterial);
		terrainMesh.userData = { kind: 'terrain' };
		scene.add(terrainMesh);
		pickables.push(terrainMesh);

		const contourGeometry = new mod.BufferGeometry();
		contourGeometry.setAttribute('position', new mod.BufferAttribute(buffers.contours.positions, 3));
		contourGeometry.setAttribute('color', new mod.BufferAttribute(buffers.contours.colors, 4));
		sceneGeometries.push(contourGeometry);
		const contourMaterial = new mod.LineBasicMaterial({
			vertexColors: true,
			transparent: true,
			opacity: 1,
			depthWrite: false
		});
		sceneMaterials.push(contourMaterial);
		contourLines = new mod.LineSegments(contourGeometry, contourMaterial);
		contourLines.renderOrder = 2;
		scene.add(contourLines);

		const cutawayGeometry = buildGeometryFromBuffers(buffers.cutaway, true);
		sceneGeometries.push(cutawayGeometry);
		const cutawayMaterial = new mod.MeshLambertMaterial({
			vertexColors: true,
			side: mod.DoubleSide,
			emissive: new mod.Color(0x0b1c24),
			emissiveIntensity: 0.25
		});
		sceneMaterials.push(cutawayMaterial);
		cutawayMesh = new mod.Mesh(cutawayGeometry, cutawayMaterial);
		cutawayMesh.userData = { kind: 'cutaway' };
		cutawayMesh.renderOrder = 1;
		scene.add(cutawayMesh);
		pickables.push(cutawayMesh);

		const waterColor = new mod.Color(preset.water_optical_presets[optics.presetKey]?.surface.hex ?? '#7ce2de');
		const waterMaterial = new mod.MeshPhongMaterial({
			color: waterColor,
			transparent: true,
			opacity: optics.opacity,
			depthWrite: false,
			side: mod.DoubleSide,
			emissive: new mod.Color(preset.water_optical_presets[optics.presetKey]?.mid.hex ?? '#288d9b'),
			emissiveIntensity: 0.22,
			specular: new mod.Color('#c8fbf7'),
			shininess: 48
		});
		sceneMaterials.push(waterMaterial);
		waterMesh = new mod.Mesh(new mod.BufferGeometry(), waterMaterial);
		waterMesh.userData = { kind: 'water' };
		waterMesh.renderOrder = 4;
		scene.add(waterMesh);
		pickables.push(waterMesh);

		sliceMesh = new mod.Mesh(new mod.BufferGeometry(), new mod.MeshBasicMaterial({
			vertexColors: true,
			transparent: true,
			opacity: 0.78,
			side: mod.DoubleSide,
			depthWrite: false
		}));
		sceneMaterials.push(sliceMesh.material as ThreeTypes.Material);
		sliceMesh.visible = false;
		sliceMesh.userData = { kind: 'slice' };
		sliceMesh.renderOrder = 5;
		scene.add(sliceMesh);
		pickables.push(sliceMesh);
	}

	async function buildStaticSceneAsync(): Promise<void> {
		const buffers = await buildTwinStaticBuffersChunked();
		applyStaticSceneBuffers(buffers);
	}

	function updateWaterAndSlice(): void {
		if (!waterMesh || !sliceMesh || !THREE.mod) return;
		const mod = THREE.mod;
		const waterBuffers = buildWaterBuffers(
			grids,
			layout,
			effectiveWaterDeltaM() * layout.verticalScale
		);
		const oldWaterGeom = waterMesh.geometry;
		const newWaterGeom = new mod.BufferGeometry();
		newWaterGeom.setAttribute('position', new mod.BufferAttribute(waterBuffers.positions, 3));
		newWaterGeom.setIndex(new mod.BufferAttribute(waterBuffers.indices, 1));
		newWaterGeom.computeVertexNormals();
		waterMesh.geometry = newWaterGeom;
		oldWaterGeom.dispose();
		waterMesh.position.y = 0;
		const waterMaterial = waterMesh.material as ThreeTypes.MeshPhongMaterial;
		waterMaterial.opacity = optics.opacity;
		waterMaterial.color.set(
			preset.water_optical_presets[optics.presetKey]?.surface.hex ?? '#7ce2de'
		);
		waterMaterial.emissive.set(
			preset.water_optical_presets[optics.presetKey]?.mid.hex ?? '#288d9b'
		);
		waterMesh.visible = true;

		const sliceBuffers =
			hasBathymetry && cutawayOn
				? buildDepthSliceBuffers(grids, layout, preset, cutawayDepthM)
				: null;
		const oldSliceGeom = sliceMesh.geometry;
		if (!sliceBuffers) {
			sliceMesh.visible = false;
			sliceMesh.geometry = new mod.BufferGeometry();
			oldSliceGeom.dispose();
		} else {
			const sliceGeometry = new mod.BufferGeometry();
			sliceGeometry.setAttribute('position', new mod.BufferAttribute(sliceBuffers.positions, 3));
			sliceGeometry.setAttribute('color', new mod.BufferAttribute(sliceBuffers.colors, 4));
			sliceGeometry.setIndex(new mod.BufferAttribute(sliceBuffers.indices, 1));
			sliceGeometry.computeVertexNormals();
			sliceMesh.geometry = sliceGeometry;
			sliceMesh.visible = true;
			oldSliceGeom.dispose();
		}
		scheduleRender();
	}

	function updateEntityDynamic(): void {
		if (!entityGroup || !THREE.mod) return;
		const buffers = buildEntityBuffers(bundle, grids, layout, workshop, {
			waterDeltaM: effectiveWaterDeltaM(),
			yawDeg: cameraState.yawDeg
		});
		const byId = new Map<string, (typeof buffers.groups)[number]>(
			buffers.groups.map((group) => [String(group.canonicalId), group])
		);
		entityFirstPositions.clear();
		for (const group of buffers.groups) {
			const first = group.placements[0];
			if (first) entityFirstPositions.set(String(group.canonicalId), [...first.position]);
		}
		for (const entry of entityMeshes) {
			const group = byId.get(entry.canonicalId);
			if (!group) {
				entry.mesh.count = 0;
				continue;
			}
			const matrix = new THREE.mod.Matrix4();
			for (let i = 0; i < group.placements.length; i += 1) {
				matrix.fromArray(group.matrices, i * 16);
				entry.mesh.setMatrixAt(i, matrix);
			}
			entry.mesh.count = group.placements.length;
			entry.mesh.instanceMatrix.needsUpdate = true;
		}
		updateEntityHalo();
		updateHotspotPins();
		scheduleRender();
	}

	function buildEntities(): void {
		if (!entityGroup || !THREE.mod || !atlasTexture) return;
		const mod = THREE.mod;
		const buffers = buildEntityBuffers(bundle, grids, layout, workshop, {
			waterDeltaM: effectiveWaterDeltaM(),
			yawDeg: cameraState.yawDeg
		});
		const alphaTestMaterial = new mod.MeshBasicMaterial({
			map: atlasTexture,
			alphaTest: 0.45,
			transparent: false,
			side: mod.DoubleSide,
			depthWrite: true,
			toneMapped: false
		});
		const blendMaterial = new mod.MeshBasicMaterial({
			map: atlasTexture,
			transparent: true,
			opacity: 0.88,
			side: mod.DoubleSide,
			depthWrite: false,
			toneMapped: false
		});
		atlasMaterials.push(alphaTestMaterial, blendMaterial);
		for (const group of buffers.groups) {
			const geometry = spriteGeometry(group.workshop);
			atlasGeometries.push(geometry);
			const material = group.blendMode === 'alpha_blend' ? blendMaterial : alphaTestMaterial;
			const mesh = new mod.InstancedMesh(geometry, material, group.placements.length);
			const matrix = new mod.Matrix4();
			for (let i = 0; i < group.placements.length; i += 1) {
				matrix.fromArray(group.matrices, i * 16);
				mesh.setMatrixAt(i, matrix);
			}
			mesh.instanceMatrix.needsUpdate = true;
			mesh.frustumCulled = false;
			mesh.renderOrder = group.blendMode === 'alpha_blend' ? 7 : 6;
			mesh.userData = {
				kind: 'entity',
				canonicalId: group.canonicalId,
				itemIndices: group.itemIndices
			};
			entityGroup.add(mesh);
			entityMeshes.push({ mesh, canonicalId: group.canonicalId, itemIndices: group.itemIndices });
			pickables.push(mesh);
		}
	}

	function onContextLost(event: Event): void {
		event.preventDefault();
		if (destroyed || webglLifecycle !== 'live') return;
		webglLifecycle = 'lost';
		stopMotionLoop();
		if (rafHandle) cancelAnimationFrame(rafHandle);
		rafHandle = 0;
		contextLost = true;
		interactionHint = '3B sahne duraklatıldı; görünüm yeniden yükleniyor.';
	}

	function onContextRestored(): void {
		if (destroyed || !renderer || !scene || !camera || webglLifecycle !== 'lost') return;
		webglLifecycle = 'live';
		contextLost = false;
		interactionHint = '';
		appliedViewportKey = '';
		updateCameraAspect();
		updateEntityDynamic();
		scheduleRender();
		if (!reducedMotion && !motionPaused && !offscreenPaused) startMotionLoop();
	}

	function disposeWebGL(): void {
		stopMotionLoop();
		if (rafHandle) cancelAnimationFrame(rafHandle);
		rafHandle = 0;
		resizeObserver?.disconnect();
		resizeObserver = null;
		if (canvasEl) {
			canvasEl.removeEventListener('webglcontextlost', onContextLost);
			canvasEl.removeEventListener('webglcontextrestored', onContextRestored);
		}
		disposeSceneObjects();
		atlasTexture?.dispose();
		atlasTexture = null;
		renderer?.dispose();
		renderer = null;
		scene = null;
		camera = null;
		THREE.mod = null;
		appliedViewportKey = '';
		ready = false;
		contextLost = false;
	}

	async function initWebGL(): Promise<void> {
		if (
			!canvasEl ||
			webglLifecycle === 'initializing' ||
			webglLifecycle === 'live' ||
			webglLifecycle === 'lost'
		) {
			return;
		}
		webglLifecycle = 'initializing';
		try {
			const mod = await import('three');
			if (webglDisposed()) return;
			THREE.mod = mod;
			const canvas = canvasEl;
			if (!canvas) return;
			// Probe on the real stage canvas and hand the exact context to Three,
			// so no separate context needs to be leaked or explicitly lost.
			const contextAttributes: WebGLContextAttributes = {
				antialias: true,
				alpha: true,
				depth: true,
				stencil: true,
				premultipliedAlpha: true,
				preserveDrawingBuffer: false,
				powerPreference: 'low-power'
			};
			const stageContext = (canvas.getContext('webgl2', contextAttributes) ??
				canvas.getContext('webgl', contextAttributes)) as
				| WebGL2RenderingContext
				| WebGLRenderingContext
				| null;
			if (!stageContext) throw new Error('WebGL context unavailable');
			const glRenderer = new mod.WebGLRenderer({
				canvas,
				context: stageContext,
				antialias: true,
				alpha: true,
				powerPreference: 'low-power'
			});
			glRenderer.outputColorSpace = mod.SRGBColorSpace;
			glRenderer.setClearColor(TWIN_CLEAR_COLOR, TWIN_CLEAR_ALPHA);
			renderer = glRenderer;
			scene = new mod.Scene();
			camera = new mod.OrthographicCamera(-60, 60, 60, -60, 0.1, 1000);

			const hemi = new mod.HemisphereLight(0xe4f4f1, 0x0e252c, 0.95);
			scene.add(hemi);
			const sun = new mod.DirectionalLight(0xfff3da, 2.45);
			sun.position.set(-68, 108, 52);
			scene.add(sun);
			const fill = new mod.DirectionalLight(0x62c8cf, 0.62);
			fill.position.set(60, 32, -72);
			scene.add(fill);

			atlasTexture = await loadAtlasTexture();
			if (webglDisposed()) {
				disposeWebGL();
				return;
			}
			entityGroup = new mod.Group();
			scene.add(entityGroup);
			ambientGroup = new mod.Group();
			scene.add(ambientGroup);

			applyAtmosphere();
			await buildStaticSceneAsync();
			if (webglDisposed()) {
				disposeWebGL();
				return;
			}
			buildEntities();
			buildAmbient();
			updateWaterAndSlice();
			updateEntityDynamic();
			updateCameraAspect();
			builtScene = {
				bundle,
				grids,
				workshop,
				palettes,
				key: currentSceneKey()
			};
			sceneBuiltId = bundle.water_body_id;
			renderMode = 'webgl';
			ready = true;
			webglLifecycle = 'live';
			applySchedulerAction({ type: 'paused', value: motionPaused });
			applySchedulerAction({ type: 'reduced-motion', value: reducedMotion });
			applySchedulerAction({ type: 'offscreen', value: offscreenPaused });
			applySchedulerAction({
				type: 'hidden',
				value: document.visibilityState !== 'visible'
			});
			applySchedulerAction({ type: 'data-view', value: false });
			applySchedulerAction({ type: 'animating', value: !motionPaused && !reducedMotion });
			canvas.addEventListener('webglcontextlost', onContextLost, false);
			canvas.addEventListener('webglcontextrestored', onContextRestored, false);
			setCanvasCursor('grab');
			applyAffordanceHighlight();
			updateHotspotPins();
			scheduleRender();

			resizeObserver?.disconnect();
			resizeObserver = new ResizeObserver(() => {
				if (destroyed || webglLifecycle !== 'live') return;
				if (renderMode === 'webgl') {
					updateCameraAspect();
					scheduleRender();
				} else if (renderMode === 'fallback') {
					drawFallback();
				}
			});
			if (frameEl) resizeObserver.observe(frameEl);
			startMotionLoop();
		} catch (error) {
			webglLifecycle = 'idle';
			disposeWebGL();
			throw error;
		}
	}

	async function rebuildWebGLScene(): Promise<void> {
		if (
			webglLifecycle !== 'live' ||
			contextLost ||
			renderMode !== 'webgl' ||
			!scene ||
			!THREE.mod
		) {
			return;
		}
		const seq = ++rebuildSeq;
		const buffers = await buildTwinStaticBuffersChunked();
		if (
			seq !== rebuildSeq ||
			destroyed ||
			webglLifecycle !== 'live' ||
			contextLost ||
			renderMode !== 'webgl' ||
			!scene ||
			!THREE.mod
		) {
			return;
		}
		const mod = THREE.mod;
		for (const object of pickables) scene.remove(object);
		if (contourLines) scene.remove(contourLines);
		if (entityGroup) {
			for (const entry of entityMeshes) entityGroup.remove(entry.mesh);
			scene.remove(entityGroup);
		}
		if (ambientGroup) scene.remove(ambientGroup);
		disposeSceneObjects();
		pickables = [];
		entityGroup = new mod.Group();
		scene.add(entityGroup);
		ambientGroup = new mod.Group();
		scene.add(ambientGroup);
		applyAtmosphere();
		applyStaticSceneBuffers(buffers);
		buildEntities();
		buildAmbient();
		updateWaterAndSlice();
		updateEntityDynamic();
		updateAmbientMotion(motionTime / 1000);
		applyAffordanceHighlight();
		updateHotspotPins();
		builtScene = {
			bundle,
			grids,
			workshop,
			palettes,
			key: currentSceneKey()
		};
		sceneBuiltId = bundle.water_body_id;
		scheduleRender();
		if (!reducedMotion && !motionPaused && !offscreenPaused) startMotionLoop();
	}

	function startMotionLoop(): void {
		applySchedulerAction({ type: 'animating', value: true });
		if (
			reducedMotion ||
			motionPaused ||
			offscreenPaused ||
			renderMode !== 'webgl' ||
			webglLifecycle !== 'live'
		) {
			return;
		}
		scheduleRender();
	}

	function stopMotionLoop(): void {
		applySchedulerAction({ type: 'animating', value: false });
		if (rafHandle) {
			cancelAnimationFrame(rafHandle);
			rafHandle = 0;
		}
		if (waterMesh) {
			const material = waterMesh.material as ThreeTypes.MeshPhongMaterial;
			material.opacity = optics.opacity;
		}
	}

	function onVisibilityChange(): void {
		const hidden = document.visibilityState !== 'visible';
		applySchedulerAction({ type: 'hidden', value: hidden });
		if (hidden) {
			if (rafHandle) {
				cancelAnimationFrame(rafHandle);
				rafHandle = 0;
			}
		} else {
			syncRenderFrame();
		}
	}

	function setupOffscreenObserver(): void {
		if (typeof IntersectionObserver === 'undefined' || !frameEl) return;
		offscreenObserver?.disconnect();
		offscreenObserver = new IntersectionObserver(
			(entries) => {
				const entry = entries[0];
				offscreenPaused = !entry?.isIntersecting;
				applySchedulerAction({ type: 'offscreen', value: offscreenPaused });
				if (offscreenPaused) {
					if (rafHandle) {
						cancelAnimationFrame(rafHandle);
						rafHandle = 0;
					}
				} else {
					syncRenderFrame();
				}
			},
			{ threshold: 0.04 }
		);
		offscreenObserver.observe(frameEl);
	}

	function setupFallback(): void {
		renderMode = 'fallback';
		ready = true;
		applySchedulerAction({ type: 'data-view', value: true });
		applySchedulerAction({ type: 'animating', value: false });
		stopMotionLoop();
		if (rafHandle) cancelAnimationFrame(rafHandle);
		rafHandle = 0;
		// Wait for the fallback canvas to be in the DOM before drawing.
		requestAnimationFrame(() => drawFallback());
	}

	function drawFallback(): void {
		const canvas = canvasEl;
		if (!canvas) return;
		const ctx = canvas.getContext('2d');
		if (!ctx) {
			if (contextLost) {
				renderMode = 'fallback';
				return;
			}
			renderMode = 'error';
			errorMessage = '2B yedek tuval bağlamı açılamadı.';
			return;
		}
		const width = Math.max(320, canvas.clientWidth);
		const height = Math.max(280, canvas.clientHeight);
		const dpr = Math.min(window.devicePixelRatio || 1, sceneMaxPixelRatio());
		if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
			canvas.width = Math.round(width * dpr);
			canvas.height = Math.round(height * dpr);
		}
		ctx.save();
		ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
		ctx.fillStyle = preset.ui_tokens.bg?.hex ?? '#06171c';
		ctx.fillRect(0, 0, width, height);
		const diagram = buildFallbackDiagram(bundle, grids, layout, preset, workshop, {
			waterDeltaM: effectiveWaterDeltaM()
		});
		let minX = Infinity;
		let maxX = -Infinity;
		let minY = Infinity;
		let maxY = -Infinity;
		for (const cell of diagram.cells) {
			for (const [x, y] of cell.points) {
				if (x < minX) minX = x;
				if (x > maxX) maxX = x;
				if (y < minY) minY = y;
				if (y > maxY) maxY = y;
			}
		}
		const spanX = Math.max(0.01, maxX - minX);
		const spanY = Math.max(0.01, maxY - minY);
		const scale = Math.min((width * 0.86) / spanX, (height * 0.82) / spanY);
		const cx = width / 2 - ((minX + maxX) / 2) * scale;
		const cy = height / 2 + ((minY + maxY) / 2) * scale;
		const tx = (x: number): number => cx + x * scale;
		const ty = (y: number): number => cy - y * scale;
		for (const cell of diagram.cells) {
			ctx.beginPath();
			cell.points.forEach(([x, y], index) => {
				if (index === 0) ctx.moveTo(tx(x), ty(y));
				else ctx.lineTo(tx(x), ty(y));
			});
			ctx.closePath();
			ctx.fillStyle = cell.color;
			ctx.globalAlpha = cell.kind === 'water' ? 0.86 : 1;
			ctx.fill();
			ctx.globalAlpha = 1;
			ctx.strokeStyle = cell.kind === 'water' ? 'rgba(191,224,220,0.22)' : 'rgba(5,18,23,0.28)';
			ctx.lineWidth = 0.6;
			ctx.stroke();
		}
		for (const entity of diagram.entities) {
			const ex = tx(entity.x);
			const ey = ty(entity.y);
			ctx.beginPath();
			ctx.arc(ex, ey, 4.5, 0, Math.PI * 2);
			ctx.fillStyle = entity.color;
			ctx.fill();
			ctx.lineWidth = 1.5;
			ctx.strokeStyle = '#06171c';
			ctx.stroke();
		}
		ctx.restore();
	}

	function openEntityAt(index: number): void {
		const item = bundle.entities.items[index];
		if (!item) return;
		const workshopEntity = workshop.entities.find((entry) => entry.id === item.canonical_id);
		onEvidence(buildEntityRequest(bundle, item, workshopEntity));
	}

	function handlePick(event: PointerEvent): void {
		if (!renderer || !camera || !canvasEl || !THREE.mod || pointerState.moved) return;
		const target = pickAt(event.clientX, event.clientY);
		if (!target) {
			selectedId = null;
			setHoveredId(null);
			hideTooltip(true);
			applyAffordanceHighlight();
			return;
		}
		selectTarget(target);
		showTooltipFor(target, event.clientX, event.clientY, true);
		openTarget(target);
	}

	function onPointerDown(event: PointerEvent): void {
		if (renderMode !== 'webgl' || !canvasEl) return;
		pointerState.active = true;
		pointerState.moved = false;
		pointerState.downX = event.clientX;
		pointerState.downY = event.clientY;
		pointerState.lastX = event.clientX;
		pointerState.lastY = event.clientY;
		pointerState.orbit = event.button === 2 || event.shiftKey;
		setCanvasCursor('grabbing');
		if (!tooltipTarget?.pinned) hideTooltip(true);
		canvasEl.setPointerCapture?.(event.pointerId);
	}

	function onPointerMove(event: PointerEvent): void {
		if (renderMode !== 'webgl' || !canvasEl) return;
		if (!pointerState.active) {
			if (event.pointerType !== 'touch') scheduleHoverRaycast(event.clientX, event.clientY);
			return;
		}
		const dx = event.clientX - pointerState.lastX;
		const dy = event.clientY - pointerState.lastY;
		pointerState.lastX = event.clientX;
		pointerState.lastY = event.clientY;
		if (Math.hypot(event.clientX - pointerState.downX, event.clientY - pointerState.downY) > 5) {
			pointerState.moved = true;
		}
		if (!pointerState.moved) return;
		if (pointerState.orbit) {
			cameraState.yawDeg += dx * 0.12;
			cameraState.pitchDeg += dy * 0.12;
			clampCamera();
			positionCamera();
			updateEntityDynamic();
		} else {
			const height = Math.max(1, canvasEl.clientHeight);
			const yaw = (cameraState.yawDeg * Math.PI) / 180;
			const fitWidth = Math.max(layout.sceneWidth, layout.sceneHeight) * 1.38;
			let fitHeight = fitWidth / (canvasEl.clientWidth / height);
			if (fitHeight < 92) fitHeight = 92;
			const worldPerPixel = fitHeight / cameraState.zoom / height;
			cameraState.targetX -= dx * worldPerPixel * Math.cos(yaw);
			cameraState.targetZ += dx * worldPerPixel * Math.sin(yaw);
			cameraState.targetX -= dy * worldPerPixel * Math.sin(yaw);
			cameraState.targetZ -= dy * worldPerPixel * Math.cos(yaw);
			clampCamera();
			positionCamera();
		}
	}

	function onPointerUp(event: PointerEvent): void {
		if (!pointerState.active) return;
		pointerState.active = false;
		canvasEl?.releasePointerCapture?.(event.pointerId);
		if (!pointerState.moved && event.button === 0) handlePick(event);
		pointerState.moved = false;
		if (renderMode === 'webgl') {
			const hover = pickAt(event.clientX, event.clientY);
			setCanvasCursor(hover ? 'pointer' : 'grab');
		}
	}

	function onPointerLeave(): void {
		if (!pointerState.active) clearHoverState();
	}

	function onWheel(event: WheelEvent): void {
		if (renderMode !== 'webgl') return;
		event.preventDefault();
		const factor = Math.exp(-event.deltaY * 0.0012);
		cameraState.zoom = clamp(cameraState.zoom * factor, TWIN_MIN_ZOOM, TWIN_MAX_ZOOM);
		updateCameraAndBillboards();
	}

	function zoomBy(delta: number): void {
		cameraState.zoom = clamp(cameraState.zoom + delta, TWIN_MIN_ZOOM, TWIN_MAX_ZOOM);
		updateCameraAndBillboards();
	}

	function orbitBy(deltaYaw: number, deltaPitch = 0): void {
		cameraState.yawDeg = clamp(cameraState.yawDeg + deltaYaw, TWIN_MIN_YAW_DEG, TWIN_MAX_YAW_DEG);
		cameraState.pitchDeg = clamp(
			cameraState.pitchDeg + deltaPitch,
			TWIN_MIN_PITCH_DEG,
			TWIN_MAX_PITCH_DEG
		);
		updateCameraAndBillboards();
	}

	function handleStageKeydown(event: KeyboardEvent): void {
		const key = event.key;
		if (key === 'ArrowLeft') {
			event.preventDefault();
			cameraState.targetX -= layout.sceneWidth * 0.05;
			updateCameraAndBillboards();
		} else if (key === 'ArrowRight') {
			event.preventDefault();
			cameraState.targetX += layout.sceneWidth * 0.05;
			updateCameraAndBillboards();
		} else if (key === 'ArrowUp') {
			event.preventDefault();
			cameraState.targetZ -= layout.sceneHeight * 0.05;
			updateCameraAndBillboards();
		} else if (key === 'ArrowDown') {
			event.preventDefault();
			cameraState.targetZ += layout.sceneHeight * 0.05;
			updateCameraAndBillboards();
		} else if (key === '+' || key === '=') {
			event.preventDefault();
			zoomBy(0.18);
		} else if (key === '-') {
			event.preventDefault();
			zoomBy(-0.18);
		} else if (key === 'r' || key === 'R') {
			event.preventDefault();
			resetCamera();
		} else if (key === '[') {
			event.preventDefault();
			orbitBy(-5);
		} else if (key === ']') {
			event.preventDefault();
			orbitBy(5);
		}
	}

	function toggleMotion(): void {
		motionPaused = !motionPaused;
		applySchedulerAction({ type: 'paused', value: motionPaused });
		if (motionPaused) {
			stopMotionLoop();
			scheduleRender();
		} else {
			startMotionLoop();
		}
		interactionHint = motionPaused ? 'Hareket duraklatıldı' : 'Hareket açık';
	}

	function selectPreset(event: Event): void {
		const target = event.currentTarget as HTMLSelectElement;
		presetName = target.value;
	}

	function updateCutawayDepth(event: Event): void {
		const target = event.currentTarget as HTMLInputElement;
		cutawayDepthM = Number(target.value);
	}

	function updateWaterDelta(event: Event): void {
		const target = event.currentTarget as HTMLInputElement;
		waterDeltaM = Number(target.value);
	}

	$effect(() => {
		const currentBundle = bundle;
		const currentGrids = grids;
		const currentWorkshop = workshop;
		const currentPalettes = palettes;
		const name = activePresetName;
		const weatherKey = assembly?.weather.sky_hex;
		const seasonKey = assembly?.season;
		const ambientKey = assembly?.ambient_count;
		void currentGrids;
		void currentWorkshop;
		void currentPalettes;
		void name;
		void weatherKey;
		void seasonKey;
		void ambientKey;
		if (!ready || renderMode !== 'webgl') return;
		const key = currentSceneKey();
		if (
			builtScene &&
			builtScene.bundle === currentBundle &&
			builtScene.grids === currentGrids &&
			builtScene.workshop === currentWorkshop &&
			builtScene.palettes === currentPalettes &&
			builtScene.key === key
		) {
			return;
		}
		if (lastBuiltBodyId !== currentBundle.water_body_id) {
			lastBuiltBodyId = currentBundle.water_body_id;
			selectedId = null;
			hoveredId = null;
			tooltipTarget = null;
			hoveredZone = null;
			activeZoneState = null;
			waterDeltaM = 0;
			cutawayOn = false;
			cutawayDepthM = 0;
			cameraState.yawDeg = TWIN_CAMERA_YAW_DEG;
			cameraState.pitchDeg = TWIN_CAMERA_PITCH_DEG;
			cameraState.zoom = 1;
			cameraState.targetX = 0;
			cameraState.targetZ = 0;
			updateCameraAspect();
		}
		void rebuildWebGLScene();
	});

	$effect(() => {
		const delta = waterDeltaM;
		const on = cutawayOn;
		const depth = cutawayDepthM;
		void delta;
		void on;
		void depth;
		if (!ready) return;
		if (renderMode === 'webgl') {
			if (webglLifecycle !== 'live' || contextLost) return;
			updateWaterAndSlice();
			updateEntityDynamic();
			applyAffordanceHighlight();
			if (!motionPaused && !reducedMotion && !offscreenPaused) startMotionLoop();
		} else if (renderMode === 'fallback') {
			drawFallback();
		}
	});

	onMount(() => {
		isMobileViewport = window.innerWidth <= 768;
		mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
		reducedMotion = mediaQuery.matches;
		// Motion is opt-in: default paused so a stationary stage costs 0 rAF.
		motionPaused = true;
		applySchedulerAction({ type: 'reduced-motion', value: reducedMotion });
		applySchedulerAction({ type: 'paused', value: motionPaused });
		const onMediaChange = (event: MediaQueryListEvent): void => {
			reducedMotion = event.matches;
			applySchedulerAction({ type: 'reduced-motion', value: reducedMotion });
			if (reducedMotion) {
				motionPaused = true;
				applySchedulerAction({ type: 'paused', value: motionPaused });
				stopMotionLoop();
				scheduleRender();
			} else {
				scheduleRender();
			}
			applyAffordanceHighlight();
		};
		mediaQuery.addEventListener('change', onMediaChange);
		document.addEventListener('visibilitychange', onVisibilityChange);
		setupOffscreenObserver();
		cleanupMedia = () => mediaQuery?.removeEventListener('change', onMediaChange);

		void (async () => {
			try {
				await initWebGL();
			} catch {
				try {
					setupFallback();
				} catch (error) {
					renderMode = 'error';
					errorMessage =
						error instanceof Error ? error.message : 'İkiz sahnesi başlatılamadı.';
				}
			}
		})();

		return () => {
			cleanupMedia?.();
			document.removeEventListener('visibilitychange', onVisibilityChange);
			offscreenObserver?.disconnect();
			offscreenObserver = null;
		};
	});

	onDestroy(() => {
		destroyed = true;
		applySchedulerAction({ type: 'dispose' });
		webglLifecycle = 'disposed';
		if (hoverRaf) cancelAnimationFrame(hoverRaf);
		hoverRaf = 0;
		if (pinsRaf) cancelAnimationFrame(pinsRaf);
		pinsRaf = 0;
		if (tooltipClearTimer) clearTimeout(tooltipClearTimer);
		tooltipClearTimer = null;
		cleanupMedia?.();
		cleanupMedia = null;
		document.removeEventListener('visibilitychange', onVisibilityChange);
		offscreenObserver?.disconnect();
		offscreenObserver = null;
		disposeWebGL();
	});

	const staticLegend = $derived(
		preset.elevation_strata.slice(0, 6).map((stratum) => ({
			label: stratum.label_tr ?? 'Yükseklik basamağı',
			color: stratum.color.hex
		}))
	);
	const elevationScaleGradient = $derived(
		`linear-gradient(90deg, ${preset.elevation_strata.map((stratum) => stratum.color.hex).join(', ')})`
	);
	const depthScaleGradient = $derived(
		`linear-gradient(90deg, ${preset.bathymetry_strata.map((stratum) => stratum.color.hex).join(', ')})`
	);
</script>

<section
	class="twin-root nv-root twin-stage"
	class:inspector-collapsed={!inspectorOpen}
	data-testid="twin-diorama"
	data-water-body-id={bundle.water_body_id}
	data-scene-body-id={sceneBuiltId}
	data-render-mode={renderMode}
	data-hotspots={hotspotsVisible ? 'on' : 'off'}
	data-hovered-id={hoveredId ?? ''}
	data-selected-id={selectedId ?? ''}
	data-tooltip-visible={tooltipTarget ? 'true' : 'false'}
	data-hotspot-count={hotspotPins.length}
	data-mobile={isMobileViewport ? 'true' : 'false'}
	data-active-zone={activeZoneState ?? ''}
	data-halo-visible={haloVisibleState ? 'true' : 'false'}
	data-halo-groups={haloSceneCount}
>
	<div class="twin-stage-wrap">
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
		<div
			class="twin-canvas-frame"
			bind:this={frameEl}
			role="application"
			aria-label="{bundle.name} ortografik-oblik teraslı kesit dioraması; ok tuşları kaydırır, artı/eksi yakınlaştırır, köşeli parantez sınırlı yörünge döndürür"
			tabindex="0"
			data-testid="twin-stage-frame"
			data-camera-zoom={cameraTelemetry.zoom.toFixed(2)}
			data-camera-x={cameraTelemetry.targetX.toFixed(2)}
			data-camera-z={cameraTelemetry.targetZ.toFixed(2)}
			data-camera-yaw={cameraTelemetry.yawDeg.toFixed(1)}
			data-camera-pitch={cameraTelemetry.pitchDeg.toFixed(1)}
			data-has-bathymetry={hasBathymetry ? 'true' : 'false'}
			onkeydown={handleStageKeydown}
		>
			<canvas
				bind:this={canvasEl}
				class="twin-canvas"
				class:twin-canvas--fallback={renderMode === 'fallback'}
				aria-hidden="true"
				data-testid="twin-canvas"
				style:cursor={renderMode === 'fallback' ? 'default' : canvasCursor}
				onpointerdown={onPointerDown}
				onpointermove={onPointerMove}
				onpointerup={onPointerUp}
				onpointercancel={onPointerUp}
				onpointerleave={onPointerLeave}
				onwheel={onWheel}
				oncontextmenu={(event) => event.preventDefault()}
			></canvas>
			<div
				class="twin-hotspot-layer"
				id="twin-hotspot-layer"
				role="group"
				data-testid="twin-hotspot-layer"
				aria-label="Tıklanabilir 3B etiketler"
				aria-hidden={hotspotsVisible ? undefined : 'true'}
			>
				{#if hotspotsVisible}
					<svg class="twin-hotspot-stems" width="100%" height="100%" aria-hidden="true">
						{#each hotspotPins as pin (pin.key)}
							<polyline
								points={`${pin.left + 22},${pin.top + 40} ${pin.anchorX},${pin.anchorY}`}
								stroke="var(--twin-pin-stem)"
								stroke-width="1.25"
								fill="none"
								stroke-dasharray="3 3"
							/>
							<circle cx={pin.anchorX} cy={pin.anchorY} r="3.8" fill="#7CE4F0" />
						{/each}
					</svg>
					{#each hotspotPins as pin (pin.key)}
						<button
							type="button"
							class="twin-hotspot-pin"
							class:is-hovered={hoveredId === pin.id}
							class:is-active={selectedId === pin.id}
							style:left={`${pin.left}px`}
							style:top={`${pin.top}px`}
							data-testid={`twin-hotspot-pin-${pin.id}`}
							data-target-id={pin.id}
							data-kind={pin.kind}
							aria-label={`${pin.label} kanıtını aç`}
							onpointerenter={() => activatePinHover(pin)}
							onpointerleave={() => clearHovered(pin.id)}
							onfocus={() => activatePinHover(pin)}
							onblur={() => clearHovered(pin.id)}
							onclick={() => togglePinTarget(pin)}
						>
							<span class="twin-hotspot-beacon" aria-hidden="true"></span>
							<span class="twin-pin-thumb">
								{#if pin.kind === 'entity' && pin.spritePos}
									<span
										class="twin-sprite twin-sprite--22"
										style={`background-position: ${pin.spritePos};`}
										aria-hidden="true"
									></span>
								{:else}
									<span class="wp-layer-icon" aria-hidden="true">
										<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2" /><polyline points="2 17 12 22 22 17" /><polyline points="2 12 12 17 22 12" /></svg>
									</span>
								{/if}
							</span>
							<span>{pin.label}</span>
							<span class="twin-pin-chev" aria-hidden="true">›</span>
						</button>
					{/each}
				{/if}
			</div>
			<aside
				class="twin-hover-tooltip"
				data-testid="twin-hover-tooltip"
				aria-live="polite"
				aria-label="Seçili varlık önizlemesi"
				hidden={!tooltipData}
				style:left={`${tooltipTarget?.x ?? 0}px`}
				style:top={`${tooltipTarget?.y ?? 0}px`}
				onpointerenter={() => {
					if (tooltipClearTimer) {
						clearTimeout(tooltipClearTimer);
						tooltipClearTimer = null;
					}
				}}
				onpointerleave={scheduleTooltipHide}
			>
				{#if tooltipData}
					<div class="tt-top">
						<span class="tt-thumb">
							{#if tooltipData.kind === 'entity' && tooltipData.spritePos}
								<span
									class="twin-sprite twin-sprite--48"
									style={`background-position: ${tooltipData.spritePos};`}
									aria-hidden="true"
								></span>
							{:else}
								<span class="wp-layer-icon" aria-hidden="true">
									<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2" /><polyline points="2 17 12 22 22 17" /><polyline points="2 12 12 17 22 12" /></svg>
								</span>
							{/if}
						</span>
						<div class="tt-meta">
							<h3 class="tt-name">{tooltipData.name}</h3>
							<div class="tt-badge-row">
								<span class="tt-tag">{tooltipData.badge}</span>
								<span class="tt-sources">{tooltipData.sources}</span>
							</div>
						</div>
					</div>
					<div class="tt-foot">
						<span class="tt-hint">Seçili 3B nokta</span>
						<button
							type="button"
							class="tt-cta"
							data-testid="twin-tooltip-cta"
							onclick={openTooltipTarget}
						>Kanıtı aç →</button>
					</div>
				{/if}
			</aside>
			{#if assembly}
				<!-- Issue #132/#138: seasonal sky wash was removed from the
				     composited backdrop; the element stays as honest season
				     telemetry so reduced-motion/season tests keep their hook. -->
				<div
					class="twin-season-wash"
					data-testid="twin-season-wash"
					data-season={assembly.season}
					aria-hidden="true"
				></div>
			{/if}
			<div class="twin-overlay twin-overlay--top">
				{#if archetypeLabel}
					<span class="twin-chip" data-testid="twin-stage-archetype">
						<b>Arketip</b> {archetypeLabel}{#if representationLabel} · {representationLabel}{/if}
					</span>
				{/if}
				{#if assembly}
					{@const SeasonIcon = SEASON_ICONS[assembly.season]}
					<span class="twin-chip" data-testid="twin-stage-season">
						<b>Mevsim</b> <SeasonIcon size={12} strokeWidth={1.75} aria-hidden="true" />
						{assembly.weather.season_label_tr}
					</span>
				{/if}
				<span class="twin-chip"><b>Yükselti aralığı</b> {bundle.contour_interval_m} m</span>
				<span class="twin-chip"><b>Yükseklik ölçeği</b> ×{layout.verticalExaggeration.toFixed(1)}</span>
				<span class="twin-chip"><b>Su yüzeyi</b> {Math.round(grids.waterElevationM)} m</span>
				{#if !hasBathymetry}
					<span class="twin-chip" data-testid="twin-no-bathymetry-chip"><b>Derinlik</b>: ölçülmüş veri yok</span>
				{/if}
			</div>
			{#if renderMode === 'fallback'}
				<p class="twin-fallback-note" role="status" data-testid="twin-fallback-note">
					3B sahne kullanılamıyor — gerçek yükseklik ve derinlik verisinden 2B yedek görünüm gösteriliyor.
				</p>
			{/if}
			{#if renderMode === 'error'}
				<p class="twin-error" role="alert" data-testid="twin-error">{errorMessage}</p>
			{/if}
			{#if renderMode === 'webgl'}
				<p class="twin-overlay-hint nv-mono">
					Sürükle: kaydır · Shift+sürükle: sınırlı yörünge · Tekerlek: yakınlaştır · Tıkla: kanıt
				</p>
			{/if}
		</div>

		<div class="twin-controls lg-surface" data-testid="twin-controls">
			<p class="controls-title">Sahne kontrolleri</p>
			{#if hasBathymetry}
			<div class="control-group">
				<label class="control-label" for="twin-water-delta">
					Keşif senaryosu — su seviyesi {waterDeltaM === 0 ? '0 m' : `${waterDeltaM} m`}
				</label>
				<input
					id="twin-water-delta"
					class="twin-slider"
					type="range"
					min={scenarioBounds.min}
					max={scenarioBounds.max}
					step={scenarioBounds.step}
					value={waterDeltaM}
					oninput={updateWaterDelta}
					data-testid="twin-water-slider"
					aria-label="Keşif senaryosu su seviyesi değişimi (metre)"
				/>
				<p class="control-readout nv-mono" data-testid="twin-scenario-readout">
					<strong>keşif senaryosu</strong> (gözlem/tahmin değildir): alan
					{scenario.areaKm2.toFixed(2)} km² (kayıp {scenario.areaLossKm2.toFixed(2)} km²) · hacim
					{scenario.volumeKm3.toFixed(2)} km³ (kayıp %{(scenario.volumeFractionLost * 100).toFixed(1)})
					{#if scenario.atMaxDrawdown}· seviye–alan–hacim eğrisinin sonuna ulaşıldı{/if}
				</p>
			</div>

			<div class="control-group control-group--cutaway">
				<label class="control-check" for="twin-cutaway-toggle">
					<input
						id="twin-cutaway-toggle"
						type="checkbox"
						checked={cutawayOn}
						onchange={(event) => (cutawayOn = (event.currentTarget as HTMLInputElement).checked)}
						data-testid="twin-cutaway-toggle"
					/>
					<span>Kesit derinlik düzlemini aç</span>
				</label>
				<label class="control-label" for="twin-cutaway-depth">
					Kesit derinliği {cutawayDepthM} m
				</label>
				<input
					id="twin-cutaway-depth"
					class="twin-slider"
					type="range"
					min="0"
					max={cutawayDepthMax}
					step="0.5"
					value={cutawayDepthM}
					oninput={updateCutawayDepth}
					disabled={!cutawayOn}
					data-testid="twin-cutaway-depth"
					aria-label="Kesit derinlik düzlemi (metre)"
				/>
			</div>
			{:else}
			<div class="control-group control-group--no-bathy" data-testid="twin-no-bathymetry">
				<p class="control-label">Derinlik verisi</p>
				<p class="control-readout nv-mono">
					<strong>Ölçülmüş derinlik verisi yok</strong>: düz su yüzeyi gösterilir; kesit çanağı,
					kesit derinlik düzlemi ve su seviyesi senaryosu devre dışıdır.
				</p>
			</div>
			{/if}

			<div class="control-group control-group--buttons">
				<label class="control-label" for="twin-preset-select">Palet</label>
				<select
					id="twin-preset-select"
					class="twin-select lg-pill-glass"
					value={activePresetName}
					onchange={selectPreset}
					data-testid="twin-preset-select"
				>
					{#each presetOptions as option (option)}
						<option value={option}>
							{paletteLabel(option)}
						</option>
					{/each}
				</select>
				<div class="button-row" role="group" aria-label="Kamera denetimleri">
					<button type="button" class="twin-btn lg-pill-glass" onclick={() => zoomBy(0.18)} data-testid="twin-zoom-in">Yakınlaştır +</button>
					<button type="button" class="twin-btn lg-pill-glass" onclick={() => zoomBy(-0.18)} data-testid="twin-zoom-out">Uzaklaştır −</button>
					<button type="button" class="twin-btn lg-pill-glass" onclick={() => orbitBy(-5)} data-testid="twin-orbit-left">Döndür ↺</button>
					<button type="button" class="twin-btn lg-pill-glass" onclick={() => orbitBy(5)} data-testid="twin-orbit-right">Döndür ↻</button>
					<button type="button" class="twin-btn lg-pill-glass" onclick={resetCamera} data-testid="twin-reset-camera">Görünümü sıfırla</button>
					<button type="button" class="twin-btn lg-pill-glass" onclick={toggleMotion} data-testid="twin-motion-toggle" aria-pressed={!motionPaused}>
						{motionPaused ? 'Hareketi başlat' : 'Hareketi duraklat'}
					</button>
				</div>
				{#if interactionHint}
					<p class="control-hint" role="status">{interactionHint}</p>
				{/if}
				{#if reducedMotion}
					<p class="control-hint" data-testid="twin-reduced-motion">
						Azaltılmış hareket tercihi açık: sahne varsayılan olarak statik.
					</p>
				{/if}
			</div>
		</div>
	</div>

	<div class="twin-gesture-wrap">
		<div class="twin-gesture-bar lg-surface" role="region" aria-label="Sahne etkileşim ipucu">
			<span class="gesture-copy gesture-copy--desktop">{TWIN_GESTURE_COPY.desktop}</span>
			<span class="gesture-copy gesture-copy--touch">{TWIN_GESTURE_COPY.touch}</span>
			<button
				type="button"
				class="gesture-toggle"
				data-testid="twin-hotspot-toggle"
				aria-pressed={hotspotsVisible}
				aria-controls="twin-hotspot-layer"
				onclick={toggleHotspots}
			>
				<span class="gesture-dot" aria-hidden="true"></span>
				<span>{TWIN_GESTURE_COPY.toggle_label}</span>
			</button>
		</div>
	</div>

	<aside class="twin-side lg-workshop-panel lg-surface" aria-label="İkiz veri ve kanıt panelleri">
		<div class="wp-head">
			<div class="wp-title-row">
				<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>
				<h2 class="wp-title">Varlık Atölyesi</h2>
			</div>
			<button
				type="button"
				class="lg-pill-glass inspector-toggle"
				aria-expanded={inspectorOpen}
				data-testid="twin-inspector-toggle"
				onclick={() => (inspectorOpen = !inspectorOpen)}
			>
				{inspectorOpen ? 'Gizle' : 'Göster'}
			</button>
		</div>
		<div class="wp-body" hidden={!inspectorOpen}>
			<section class="twin-card" aria-labelledby="twin-entities-h">
				<h3 id="twin-entities-h" class="twin-card-title">
					Varlık işaretçileri · {bundle.entities.items.length}
				</h3>
				<p class="twin-note">
					Yalnız paketteki gerçek kayıtlar çizilir; kanıtı olmayan varlıklar gösterilmez.
				</p>
				<div class="entity-buttons wp-desktop-only" role="group" aria-label="Varlık varlıkları ve kanıt kapıları">
					{#each entityGroupsDetailed as group (group.canonicalId)}
						<button
							type="button"
							class="twin-entity-btn twin-entity-card"
							class:is-hovered={hoveredId === group.canonicalId}
							class:is-active={selectedId === group.canonicalId}
							aria-pressed={selectedId === group.canonicalId}
							onclick={() => {
								selectedId = group.canonicalId;
								setHoveredId(group.canonicalId);
								openEntityAt(group.firstIndex);
							}}
							onpointerenter={() => setHoveredId(group.canonicalId)}
							onpointerleave={() => clearHovered(group.canonicalId)}
							onfocus={() => setHoveredId(group.canonicalId)}
							onblur={() => clearHovered(group.canonicalId)}
							data-testid="twin-entity-{group.canonicalId}"
							data-target-id={group.canonicalId}
							data-kind="entity"
							aria-label="{group.label} ({group.count} işaretçi) — kanıtı aç"
						>
							<span class="wp-thumb-box">
								{#if group.spritePos}
									<span
										class="twin-sprite twin-sprite--32"
										style={`background-position: ${group.spritePos};`}
										aria-hidden="true"
									></span>
								{/if}
							</span>
							<span class="wp-text">
								<span class="wp-name">{group.label}</span>
								<span class="wp-sub">{group.sub}</span>
							</span>
							<span class="wp-count nv-mono entity-count">×{group.count}</span>
							<span class="wp-chev" aria-hidden="true">›</span>
						</button>
					{/each}
				</div>
			</section>

			<section class="twin-card" aria-labelledby="twin-optics-h">
				<h3 id="twin-optics-h" class="twin-card-title">Su optiği ve kesit</h3>
				<p class="twin-mono" data-testid="twin-optics-summary">{waterMeshSummary}</p>
				<p class="twin-note">
					Optik ton/berraklık paketteki gerçek pH ve tuzluluk sınırlarından türetilir; eksik Secchi/klorofil uydurulmaz.
					{hasBathymetry
						? 'Su yüzeyi yarı saydamdır, derinlik çanağı kesitle açılır.'
						: 'Ölçülmüş derinlik verisi yok: kesit çanağı, kesit derinliği ve su seviyesi senaryosu gösterilmez; düz su yüzeyi çizilir.'}
				</p>
				<div class="evidence-actions">
					{#each layerButtons as layer (layer.zone)}
						<button
							type="button"
							class="twin-link-btn twin-layer-btn"
							class:is-hovered={hoveredId === layer.zone}
							class:is-active={selectedId === layer.zone}
							data-testid={layer.testid}
							data-target-id={layer.zone}
							data-kind="layer"
							id={layer.spec.layer_button_id}
							onclick={() => {
								selectedId = layer.zone;
								setHoveredId(layer.zone);
								onEvidence(layerButtonRequest(layer.zone));
							}}
							onpointerenter={() => setHoveredId(layer.zone)}
							onpointerleave={() => clearHoveredZone(layer.zone)}
							onfocus={() => setHoveredId(layer.zone)}
							onblur={() => clearHoveredZone(layer.zone)}
						>
							<span class="wp-layer-icon" aria-hidden="true">
								{#if layer.zone === 'water_surface'}
									<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12c2-2 4-2 6 0s4 2 6 0 4-2 6 0" /><path d="M2 17c2-2 4-2 6 0s4 2 6 0 4-2 6 0" /></svg>
								{:else if layer.zone === 'terrain_contour'}
									<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 18 6-9 4 5 3-4 5 8Z" /></svg>
								{:else if layer.zone === 'geological_cutaway'}
									<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 3 21 8 12 13 3 8 12 3" /><polyline points="3 13 12 18 21 13" /><polyline points="3 17 12 22 21 17" /></svg>
								{:else}
									<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="3" x2="12" y2="21" /><polyline points="8 7 12 3 16 7" /><polyline points="8 17 12 21 16 17" /></svg>
								{/if}
							</span>
							<span class="wp-text">
								<span class="wp-name">{layer.spec.label_tr}</span>
								<span class="wp-sub">{layer.sub} · {layer.sourceCount} kaynak</span>
							</span>
							<span class="wp-chev" aria-hidden="true">›</span>
						</button>
					{/each}
				</div>
			</section>

			<section class="twin-card" aria-labelledby="twin-legend-h">
				<h3 id="twin-legend-h" class="twin-card-title">Ölçek ve lejant</h3>
				<div class="scale-bars" data-testid="twin-metric-scales">
					<p class="scale-line nv-mono">
						<b>Yatay ölçek:</b> {(layout.widthM / 1000).toFixed(1)} × {(layout.heightM / 1000).toFixed(1)} km ·
						yükseklik ölçeği ×{layout.verticalExaggeration.toFixed(1)}
					</p>
					<p class="scale-line nv-mono">
						<b>Yükseklik:</b> {Math.round(bundle.terrain.elevation_min_m)}–{Math.round(bundle.terrain.elevation_max_m)} m
						(su üstü +{Math.round(grids.reliefAboveWaterM)} m; aralık {bundle.contour_interval_m} m)
					</p>
					<div class="scale-bar" style:background={elevationScaleGradient} aria-hidden="true"></div>
					{#if hasBathymetry}
						<p class="scale-line nv-mono">
							<b>Derinlik:</b> 0–{Math.round(bundle.bathymetry.max_depth_m ?? 0)} m
							({bundle.bathymetry.status === 'marine_bathymetry_matched'
								? 'deniz tabanı derinlik haritası (raster kaynak)'
								: bundle.bathymetry.status === 'modeled_fallback' ||
									  bundle.bathymetry.is_modeled ||
									  bundle.bathymetry.status === 'globathy_matched'
									? 'modellenmiş derinlik haritası'
									: 'derinlik verisi'})
						</p>
						<div class="scale-bar" style:background={depthScaleGradient} aria-hidden="true"></div>
					{:else}
						<p class="scale-line nv-mono" data-testid="twin-no-bathymetry-scale">
							<b>Derinlik:</b> ölçülmüş derinlik verisi yok
						</p>
					{/if}
				</div>
				<ul class="legend-list">
					{#each staticLegend as item (item.label)}
						<li><span class="legend-swatch" style:background={item.color}></span>{item.label}</li>
					{/each}
					<li><span class="legend-swatch" style:background={optics.preset.surface.hex}></span>su yüzeyi</li>
					<li>
						<span class="legend-swatch" style:background={preset.cutaway_plinth.face_left?.hex ?? '#0b1a22'}></span
						>jeolojik kesit duvarı{archetypeLabel ? ` · ${archetypeLabel}` : ''}{representationLabel ? ` (${representationLabel})` : ''}
					</li>
				</ul>
			</section>

			<a class="lg-pill-primary wp-cta" href="/sular/{bundle.water_body_id}">
				<span>Bilimsel dosyaya git →</span>
			</a>
		</div>
		<div class="wp-mobile-strip" data-testid="wp-mobile-strip" aria-label="Hızlı varlık seçici">
			{#each entityGroupsDetailed as group (group.canonicalId)}
				<button
					type="button"
					class="twin-entity-card mob-chip"
					class:is-active={selectedId === group.canonicalId}
					data-testid="twin-mobile-entity-{group.canonicalId}"
					data-target-id={group.canonicalId}
					data-kind="entity"
					aria-label="{group.label} ({group.sourceCount} kaynak) — kanıtı aç"
					onclick={() => {
						selectedId = group.canonicalId;
						setHoveredId(group.canonicalId);
						openEntityAt(group.firstIndex);
					}}
				>
					<span class="wp-thumb-box">
						{#if group.spritePos}
							<span
								class="twin-sprite twin-sprite--28"
								style={`background-position: ${group.spritePos};`}
								aria-hidden="true"
							></span>
						{/if}
					</span>
					<span class="wp-text">
						<span class="wp-name">{group.label}</span>
						<span class="wp-sub">{group.sourceCount} kaynak</span>
					</span>
					<span class="wp-chev" aria-hidden="true">›</span>
				</button>
			{/each}
		</div>
	</aside>
</section>

<style>
	.twin-root {
		position: relative;
		width: 100%;
		height: 100%;
		color: var(--lg-text-1);
		background: transparent;
	}
	.twin-stage-wrap {
		position: absolute;
		inset: 0;
		display: flex;
		align-items: center;
		justify-content: center;
	}
	.twin-canvas-frame {
		position: absolute;
		inset: 0;
		background: transparent;
		border: 0;
		box-shadow: none;
		overflow: hidden;
		touch-action: none;
		cursor: grab;
	}
	.twin-canvas-frame:focus-visible {
		outline: 2px solid var(--lg-focus-ring);
		outline-offset: -2px;
	}
	.twin-canvas {
		display: block;
		width: 100%;
		height: 100%;
		background: transparent;
	}
	.twin-canvas--fallback {
		cursor: default;
	}
	.twin-season-wash {
		position: absolute;
		inset: 0;
		pointer-events: none;
		background: transparent;
		opacity: 0;
		mix-blend-mode: normal;
		transition: background-color 700ms ease, opacity 700ms ease;
	}
	@media (prefers-reduced-motion: reduce) {
		.twin-season-wash {
			transition: none;
		}
	}
	/* Stage telemetry chips are kept in DOM for assertions/AT but out of the artwork. */
	.twin-overlay {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
		pointer-events: none;
	}
	.twin-chip {
		font-size: 0;
	}
	.twin-overlay-hint {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
		margin: 0;
	}
	.twin-fallback-note,
	.twin-error {
		position: absolute;
		left: 50%;
		transform: translateX(-50%);
		bottom: 120px;
		max-width: min(640px, calc(100% - 48px));
		margin: 0;
		padding: 10px 14px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-conflict-card-bg);
		color: var(--lg-conflict-text-1);
		font-size: 12.5px;
		text-align: center;
		z-index: 5;
	}
	.twin-controls {
		position: fixed;
		left: 24px;
		bottom: 24px;
		width: 336px;
		max-height: min(236px, calc(100dvh - var(--lg-nav-clearance) - 48px));
		overflow-y: auto;
		overscroll-behavior: contain;
		scroll-padding-block: 8px;
		scrollbar-width: thin;
		scrollbar-color: rgba(255, 255, 255, 0.34) transparent;
		z-index: 20;
		display: flex;
		flex-direction: column;
		gap: 10px;
		padding: 14px 16px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-nav-fill);
		color: var(--lg-text-1);
	}
	.controls-title {
		margin: 0;
		font-family: var(--lg-font-mono);
		font-size: 10.5px;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		color: var(--lg-text-muted);
	}
	.control-group {
		display: flex;
		flex-direction: column;
		gap: 4px;
		min-width: 0;
	}
	.control-label {
		display: block;
		color: var(--lg-text-2);
		font-family: var(--lg-font-body);
		font-size: 11px;
		line-height: 1.35;
	}
	.twin-slider {
		width: 100%;
		min-height: 44px;
		height: 44px;
		accent-color: var(--lg-chart-line);
	}
	.control-readout,
	.control-hint {
		margin: 0;
		color: var(--lg-text-muted);
		font-family: var(--lg-font-body);
		font-size: 10.5px;
		line-height: 1.4;
	}
	.control-readout strong {
		color: var(--lg-text-1);
	}
	.control-check {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		min-height: 44px;
		color: var(--lg-text-1);
		font-size: 12px;
	}
	.control-check input {
		width: 20px;
		height: 20px;
		accent-color: var(--lg-chart-line);
	}
	.button-row {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-top: 4px;
	}
	.twin-btn,
	.twin-link-btn,
	.twin-select {
		min-height: 44px;
		border-radius: var(--lg-radius-pill);
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		font-size: 11.5px;
		padding: 8px 11px;
		cursor: pointer;
		text-align: left;
	}
	.twin-entity-btn {
		min-height: 48px;
		border: 1px solid var(--twin-card-border);
		border-radius: 14px;
		background: var(--twin-card-bg);
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		font-size: 12px;
		padding: 7px 10px;
		cursor: pointer;
		text-align: left;
		box-shadow: none;
		transition: transform var(--lg-dur-fast) var(--lg-ease-spring),
			background-color var(--lg-dur-fast) var(--lg-ease-spring),
			border-color var(--lg-dur-fast) var(--lg-ease-spring),
			box-shadow var(--lg-dur-fast) var(--lg-ease-spring);
	}
	.twin-entity-btn:hover,
	.twin-entity-btn.is-hovered {
		background: var(--twin-card-bg-hover);
		border-color: var(--twin-halo-inner);
		transform: translate3d(0, -1px, 0);
		box-shadow: 0 0 0 1px var(--twin-halo-glow);
	}
	.twin-entity-btn.is-active {
		background: var(--twin-card-bg-active);
		border-color: var(--twin-card-border-active);
		box-shadow: 0 0 0 2px var(--twin-halo-glow);
	}
	.twin-select {
		width: 100%;
	}
	.twin-select option {
		color: #052c3e;
	}
	.twin-side {
		position: fixed;
		top: var(--lg-nav-clearance);
		right: 24px;
		width: 312px;
		max-height: calc(100dvh - var(--lg-nav-clearance) - 120px);
		overflow-y: auto;
		overscroll-behavior: contain;
		scrollbar-width: thin;
		scrollbar-color: rgba(255, 255, 255, 0.34) transparent;
		z-index: 20;
		display: flex;
		flex-direction: column;
		gap: 12px;
		padding: 18px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-nav-fill);
		color: var(--lg-text-1);
	}
	.wp-head {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 8px;
	}
	.wp-title-row {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.wp-title {
		margin: 0;
		font-size: 15px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.inspector-toggle {
		min-height: 44px;
		padding: 0 12px;
		font-size: 12px;
	}
	.wp-body {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.wp-body[hidden] {
		display: none;
	}
	.twin-card {
		display: flex;
		flex-direction: column;
		gap: 8px;
		padding: 12px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-glass-row-bg);
		border: 1px solid var(--lg-glass-row-border);
		box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18);
	}
	.twin-card-title {
		margin: 0;
		font-family: var(--lg-font-body);
		font-size: 12px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.twin-mono,
	.twin-note,
	.scale-line {
		margin: 0;
		font-size: 11px;
		line-height: 1.45;
		color: var(--lg-text-2);
		overflow-wrap: anywhere;
	}
	.twin-note {
		color: var(--lg-text-muted);
	}
	.evidence-actions {
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.twin-link-btn {
		width: 100%;
	}
	.twin-link-btn.twin-layer-btn {
		min-height: 44px;
		padding: 6px 10px;
		border-radius: 14px;
		border: 1px solid var(--twin-card-border);
		background: var(--twin-card-bg);
		color: var(--lg-text-1);
		display: flex;
		align-items: center;
		gap: 10px;
		font-size: 12px;
		box-shadow: none;
	}
	.twin-link-btn.twin-layer-btn:hover,
	.twin-link-btn.twin-layer-btn.is-hovered {
		background: var(--twin-card-bg-hover);
		border-color: var(--twin-halo-inner);
		transform: translate3d(0, -1px, 0);
		box-shadow: 0 0 0 1px var(--twin-halo-glow);
	}
	.twin-link-btn.twin-layer-btn.is-active {
		background: var(--twin-card-bg-active);
		border-color: var(--twin-card-border-active);
		box-shadow: 0 0 0 2px var(--twin-halo-glow);
	}
	.legend-list {
		list-style: none;
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 5px 8px;
		padding: 0;
		margin: 0;
		font-size: 10.5px;
		color: var(--lg-text-2);
	}
	.legend-list li {
		display: flex;
		align-items: center;
		gap: 6px;
		min-width: 0;
	}
	.legend-swatch {
		width: 12px;
		height: 12px;
		flex: none;
		border-radius: 3px;
	}
	.scale-bars {
		padding: 8px;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-row-bg);
		border: 1px solid var(--lg-glass-row-border);
	}
	.scale-bar {
		height: 7px;
		margin: 0 0 6px;
		border-radius: 9999px;
	}
	.entity-buttons {
		display: flex;
		flex-direction: column;
		gap: 6px;
		overflow: visible;
	}
	.twin-entity-btn {
		display: flex;
		align-items: center;
		justify-content: flex-start;
		gap: 10px;
		width: 100%;
		padding: 7px 10px;
		font-size: 12px;
		font-weight: 600;
	}
	.entity-count {
		flex: none;
		color: var(--lg-text-muted);
	}
	.wp-cta {
		width: 100%;
		font-size: 13px;
		text-decoration: none;
	}
	@media (max-width: 1024px) {
		.twin-root {
			height: auto;
		}
		.twin-stage-wrap {
			position: relative;
			inset: auto;
			flex-direction: column;
		}
		.twin-canvas-frame {
			position: relative;
			inset: auto;
			width: 100%;
			height: 46dvh;
			min-height: 300px;
			border-radius: var(--lg-radius-card);
		}
		.twin-side {
			position: relative;
			top: auto;
			right: auto;
			width: auto;
			max-height: none;
			margin: 12px var(--lg-gutter-mobile);
			overflow: visible;
		}
		.twin-controls {
			position: relative;
			left: auto;
			bottom: auto;
			width: auto;
			max-height: none;
			margin: 12px var(--lg-gutter-mobile) 96px;
			overflow: visible;
		}
	}
	@media (max-width: 640px) {
		.legend-list {
			grid-template-columns: 1fr;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.twin-btn,
		.twin-link-btn,
		.twin-entity-btn {
			transition: none;
		}
	}
	@media (prefers-reduced-transparency: reduce) {
		.twin-side,
		.twin-controls {
			background: var(--lg-glass-solid-fallback);
			backdrop-filter: none;
			-webkit-backdrop-filter: none;
		}
	}
	@media (forced-colors: active) {
		.twin-side,
		.twin-controls,
		.twin-card {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}
</style>
