<script lang="ts">
	import { onDestroy, onMount, untrack } from 'svelte';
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
		TWIN_SEASONS,
		twinSeasonLabel,
		type TwinAmbientPlacement,
		type TwinAssembly,
		type TwinSeason
	} from '$lib/twinAssembler';
	import {
		entityVisibleInSeason,
		resolveSeasonProfile,
		seasonAmbientPalette
	} from '$lib/twinSeasons';
	import {
		TWIN_FLOCK_TRANSFORM_STRIDE,
		TWIN_MAX_FLOCK_BIRDS,
		buildFlockBirdSpecs,
		buildIceRimBuffers,
		buildPrecipitationField,
		buildRippleSpecs,
		buildTaperedWingGeometryBuffers,
		ripplePulse,
		waterCentroidWorld,
		writeFlockBirdTransforms,
		writePrecipitationPositions,
		writeSeasonTerrainColors,
		type TwinPrecipitationField,
		type TwinRippleSpec,
		type TwinSeasonSceneArea
	} from '$lib/twinWeatherSystem';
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
	import { guildLabel } from '$lib/copy';
	import type { TwinSceneAnchor } from '$lib/twinBriefingHud';
	import {
		TWIN_HALO_SPEC,
		TWIN_ZONE_IDS,
		TWIN_ZONE_SPEC,
		twinEntitySourceCount,
		twinSpritePosition,
		twinZoneLabel,
		twinZoneSourceCount,
		twinZoneTooltip,
		type TwinZoneId
	} from '$lib/twinAffordance';
	import {
		dictionaryFor,
		entityName,
		formatMessage,
		locale,
		tIn,
		type CanonicalEntityId,
		type DictionaryKey
	} from '$lib/i18n';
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
		onEvidence,
		pausedByView = false,
		waterDeltaM = $bindable(0),
		cutawayOn = $bindable(false),
		cutawayDepthM = $bindable(0),
		presetName = $bindable(''),
		motionPaused = $bindable(true),
		selectedId = $bindable<string | null>(null),
		hotspotsVisible = $bindable(true),
		onBriefingAnchors = null,
		onRegisterControls = null
	}: {
		bundle: TwinBundle;
		grids: DecodedTwinGrids;
		workshop: TwinWorkshopManifest;
		palettes: TwinTerrainPalettes;
		assembly?: TwinAssembly | null;
		archetypeLabel?: string;
		representationLabel?: string;
		onEvidence: (request: DrawerRequest) => void;
		pausedByView?: boolean;
		waterDeltaM?: number;
		cutawayOn?: boolean;
		cutawayDepthM?: number;
		presetName?: string;
		motionPaused?: boolean;
		selectedId?: string | null;
		hotspotsVisible?: boolean;
		onBriefingAnchors?: ((anchors: TwinSceneAnchor[]) => void) | null;
		onRegisterControls?: ((api: {
			zoomBy: (delta: number) => void;
			orbitBy: (deltaYaw: number) => void;
			resetCamera: () => void;
		}) => void) | null;
	} = $props();

	const messages = $derived(dictionaryFor($locale));
	type RenderMode = 'loading' | 'webgl' | 'fallback' | 'error';
	type WebglLifecycle = 'idle' | 'initializing' | 'live' | 'lost' | 'disposed';

	let canvasEl = $state<HTMLCanvasElement | null>(null);
	let frameEl = $state<HTMLDivElement | null>(null);
	let renderMode = $state<RenderMode>('loading');
	let errorMessage = $state('');
	let errorKey = $state<DictionaryKey | null>(null);
	const displayError = $derived(errorKey ? messages[errorKey] : errorMessage);
	let reducedMotion = $state(false);
	let interactionHint = $state('');
	let offscreenPaused = $state(false);
	let contextLost = $state(false);
	let hoveredId = $state<string | null>(null);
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
	let activeSeasonState = $state<TwinSeason>('spring');

	const layout = $derived(computeTwinLayout(bundle, grids));
	const activeSeasonProfile = $derived(resolveSeasonProfile(activeSeasonState));
	const hasBathymetry = $derived(hasTwinBathymetry(bundle));
	const activePresetName = $derived(presetName || defaultPresetName(palettes));
	const preset = $derived(resolvePalettePreset(palettes, activePresetName));
	const optics = $derived(selectWaterOptics(bundle, preset, $locale));
	const entityGroups = $derived.by(() => {
		const map = new Map<
			string,
			{ canonicalId: string; guild: string; label: string; count: number; firstIndex: number }
		>();
		bundle.entities.items.forEach((item, index) => {
			const existing = map.get(item.canonical_id);
			let label = $locale === 'en' ? tIn($locale, 'copy.entityFallback') : (workshop.entities.find((entry) => entry.id === item.canonical_id)?.name_tr ?? item.canonical_id);
			try {
				label = entityName(item.canonical_id as CanonicalEntityId, $locale);
			} catch {
				label = $locale === 'en' ? tIn($locale, 'copy.entityFallback') : (workshop.entities.find((entry) => entry.id === item.canonical_id)?.name_tr ?? item.canonical_id);
			}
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
		return [...map.values()].sort((a, b) => a.label.localeCompare(b.label, $locale === 'en' ? 'en' : 'tr'));
	});
	const guildSummary = $derived.by(() => {
		const counts = new Map<string, number>();
		for (const item of bundle.entities.items) {
			counts.set(item.guild, (counts.get(item.guild) ?? 0) + 1);
		}
		return [...counts.entries()];
	});
	const workshopById = $derived(
		new Map<string, (typeof workshop.entities)[number]>(
			workshop.entities.map((entry) => [entry.id as string, entry])
		)
	);
	const stageSeason = $derived<TwinSeason>(assembly?.season ?? 'spring');
	const entityGroupsDetailed = $derived(
		entityGroups
			.map((group) => {
				const ws = workshopById.get(group.canonicalId);
				return {
					...group,
					ws,
					sub: `${ws ? guildLabel(ws.guild, $locale) : group.guild} · ${
						ws?.evidence_policy === 'evidence_gated'
							? tIn($locale, 'twinEvidence.evidenced')
							: tIn($locale, 'twinEvidence.ambient')
					}`,
					spritePos: twinSpritePosition(ws),
					sourceCount: twinEntitySourceCount(bundle, group.canonicalId)
				};
			})
			.filter((group) => entityVisibleInSeason(group.ws, stageSeason))
	);
	const tooltipData = $derived.by(() => {
		const target = tooltipTarget;
		if (!target) return null;
		if (target.kind === 'entity') {
			const ws = workshopById.get(target.id);
			let name =
				($locale === 'en' ? tIn($locale, 'copy.entityFallback') : ws?.name_tr) ??
				bundle.entities.items.find((item) => item.canonical_id === target.id)?.canonical_id ??
				target.id;
			try {
				name = entityName(target.id as CanonicalEntityId, $locale);
			} catch {
				/* keep manifest name for legacy ids */
			}
			const sourceCount = twinEntitySourceCount(bundle, target.id);
			return {
				kind: 'entity' as const,
				id: target.id,
				name,
				badge: `${ws ? guildLabel(ws.guild, $locale) : tIn($locale, 'copy.entityFallback')} · ${
					ws?.evidence_policy === 'evidence_gated'
						? tIn($locale, 'twinEvidence.evidenced')
						: tIn($locale, 'twinEvidence.ambient')
				}`,
				sources: formatMessage(sourceCount === 1 ? 'common.sourceCountOne' : 'common.sourceCountMany', $locale, { count: sourceCount }),
				spritePos: twinSpritePosition(ws)
			};
		}
		const zone = target.id as TwinZoneId;
		const sourceCount = twinZoneSourceCount(bundle, zone);
		return {
			kind: 'zone' as const,
			id: zone,
			name: twinZoneLabel(zone, $locale),
			badge: twinZoneTooltip(zone, $locale),
			sources: formatMessage(sourceCount === 1 ? 'common.sourceCountOne' : 'common.sourceCountMany', $locale, { count: sourceCount }),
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
	type AmbientColorRole = 'flora' | 'flora2' | 'stone' | 'stone2' | 'benthic' | 'bird' | 'evap' | 'fixed';
	let ambientMeshes: Array<{
		mesh: ThreeTypes.InstancedMesh;
		placements: TwinAmbientPlacement[];
		baseMatrices: Float32Array;
		role: AmbientColorRole;
	}> = [];
	let hemiLight: ThreeTypes.HemisphereLight | null = null;
	let sunLight: ThreeTypes.DirectionalLight | null = null;
	let terrainBaseColors: Float32Array | null = null;
	let seasonGroup: ThreeTypes.Group | null = null;
	let precipitationMeshes: Array<{
		mesh: ThreeTypes.Points | ThreeTypes.LineSegments;
		field: TwinPrecipitationField;
		geometry: ThreeTypes.BufferGeometry;
		material: ThreeTypes.PointsMaterial | ThreeTypes.LineBasicMaterial;
		positions: Float32Array;
	}> = [];
	let rippleMeshes: Array<{
		mesh: ThreeTypes.Mesh;
		material: ThreeTypes.MeshBasicMaterial;
		spec: TwinRippleSpec;
		geometry: ThreeTypes.RingGeometry;
	}> = [];
	let iceRimMesh: ThreeTypes.Mesh | null = null;
	let iceRimGeometry: ThreeTypes.BufferGeometry | null = null;
	let iceRimMaterial: ThreeTypes.MeshBasicMaterial | null = null;
	let flockMesh: ThreeTypes.InstancedMesh | null = null;
	let flockGeometry: ThreeTypes.BufferGeometry | null = null;
	let flockMaterial: ThreeTypes.MeshBasicMaterial | null = null;
	let flockTransforms = new Float32Array(TWIN_MAX_FLOCK_BIRDS * TWIN_FLOCK_TRANSFORM_STRIDE);
	let seasonArea: TwinSeasonSceneArea | null = null;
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
	let terrainBuildCount = $state(0);
	let terrainGeometryId = $state('');
	let seasonSwitchCount = $state(0);
	let seasonInitialized = false;
	let sceneRebuildInFlight = false;
	let currentSeason: TwinSeason = 'spring';
	let builtScene: {
		bundle: TwinBundle;
		grids: DecodedTwinGrids;
		workshop: TwinWorkshopManifest;
		palettes: TwinTerrainPalettes;
		key: string;
	} | null = null;

	function currentSceneKey(): string {
		// Season changes never alter the static terrain key: they update uniforms,
		// vertex colors, particle emitters and instanced visibility in place.
		return activePresetName;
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
		updateSeasonMotion(time / 1000);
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
		emitBriefingAnchors();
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
		if (zone === 'water_surface') return buildWaterRequest(bundle, $locale);
		if (zone === 'terrain_contour') return buildTerrainRequest(bundle, $locale);
		if (zone === 'geological_cutaway') return buildGeologyRequest(bundle, $locale);
		return buildBathymetryRequest(bundle, $locale);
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
						label: twinZoneLabel(candidate.zone, $locale),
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

	function disposeSeasonEffects(): void {
		if (seasonGroup) {
			if (scene) scene.remove(seasonGroup);
			seasonGroup = null;
		}
		for (const entry of precipitationMeshes) {
			entry.geometry.dispose();
			entry.material.dispose();
		}
		precipitationMeshes = [];
		for (const entry of rippleMeshes) {
			entry.geometry.dispose();
			entry.material.dispose();
		}
		rippleMeshes = [];
		iceRimGeometry?.dispose();
		iceRimMaterial?.dispose();
		iceRimGeometry = null;
		iceRimMaterial = null;
		iceRimMesh = null;
		flockGeometry?.dispose();
		flockMaterial?.dispose();
		flockGeometry = null;
		flockMaterial = null;
		flockMesh = null;
		seasonArea = null;
		flockTransforms.fill(0);
	}

	function disposeSceneObjects(): void {
		disposeSeasonEffects();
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
		terrainBaseColors = null;
		contourLines = null;
		cutawayMesh = null;
		waterMesh = null;
		sliceMesh = null;
		entityGroup = null;
		ambientGroup = null;
		ambientMeshes = [];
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
		const profile = resolveSeasonProfile(nowAssembly.season ?? currentSeason);
		const palette = seasonAmbientPalette(profile);
		const geometric = nowAssembly.ambient.filter(
			(placement) => placement.piece !== 'ambient_underwater_drift' && placement.piece !== 'ambient_fish_silhouette' && placement.piece !== 'ambient_evaporation'
		);
		const dynamicWater = nowAssembly.ambient.filter(
			(placement) => placement.piece === 'ambient_underwater_drift' || placement.piece === 'ambient_fish_silhouette'
		);
		const placeInstances = (
			placements: TwinAmbientPlacement[],
			geometryFactory: () => ThreeTypes.BufferGeometry,
			role: AmbientColorRole,
			colorOverride?: string,
			transparent = false,
			opacity = 1
		): void => {
			if (placements.length === 0 || !ambientGroup) return;
			const geometry = geometryFactory();
			sceneGeometries.push(geometry);
			const color = colorOverride ?? palette[role as keyof typeof palette] ?? palette.flora;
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
			ambientMeshes.push({ mesh, placements, baseMatrices: base, role });
		};
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_shrub'),
			() => new mod.IcosahedronGeometry(0.8, 0),
			'flora'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_grass_tussock'),
			() => new mod.ConeGeometry(0.42, 1.5, 4),
			'flora2'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_shore_stone' || p.piece === 'ambient_littoral_pebble'),
			() => new mod.DodecahedronGeometry(0.7, 0),
			'stone'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_terrace_scree'),
			() => new mod.TetrahedronGeometry(0.55, 0),
			'stone2'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'ambient_benthic_patch'),
			() => new mod.SphereGeometry(0.6, 6, 4),
			'benthic',
			undefined,
			true,
			0.55
		);
		// Atlas v4 Row-7 ambient structures/landforms (warranted by real traits only).
		placeInstances(
			geometric.filter((p) => p.piece === 'geo_thermal_vent'),
			() => new mod.CylinderGeometry(0.32, 0.72, 1.5, 6),
			'fixed',
			'#c58f6a'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'geo_karst_sinkhole'),
			() => new mod.CylinderGeometry(0.95, 0.55, 0.35, 8),
			'stone'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'struct_bird_tower'),
			() => new mod.BoxGeometry(0.42, 2.1, 0.42),
			'fixed',
			'#9a845f'
		);
		placeInstances(
			geometric.filter((p) => p.piece === 'struct_hydro_station'),
			() => new mod.BoxGeometry(0.85, 0.75, 0.65),
			'fixed',
			'#c9d8d8'
		);
		placeInstances(
			dynamicWater,
			() => new mod.ConeGeometry(0.24, 0.9, 4),
			nowAssembly.season === 'winter' ? 'benthic' : 'bird',
			undefined,
			true,
			0.72
		);
	}

	function updateAmbientMotion(timeSeconds: number): void {
		if (!THREE.mod) return;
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

	function buildSeasonEffects(): void {
		if (!scene || !THREE.mod) return;
		const mod = THREE.mod;
		seasonGroup = new mod.Group();
		seasonGroup.name = 'twin-season-effects';
		scene.add(seasonGroup);
		seasonArea = {
			minX: -layout.sceneWidth / 2,
			maxX: layout.sceneWidth / 2,
			minZ: -layout.sceneHeight / 2,
			maxZ: layout.sceneHeight / 2,
			minY: -2,
			maxY: Math.max(26, layout.reliefAboveWaterM * layout.verticalScale + 34)
		};
		for (const season of TWIN_SEASONS) {
			const profile = resolveSeasonProfile(season);
			const field = buildPrecipitationField(profile);
			if (field.count <= 0) continue;
			const positions = new Float32Array(field.kind === 'line_segments' ? field.count * 6 : field.count * 3);
			writePrecipitationPositions(field, 0, seasonArea, positions);
			const geometry = new mod.BufferGeometry();
			geometry.setAttribute('position', new mod.BufferAttribute(positions, 3));
			let material: ThreeTypes.PointsMaterial | ThreeTypes.LineBasicMaterial;
			let mesh: ThreeTypes.Points | ThreeTypes.LineSegments;
			if (field.kind === 'line_segments') {
				const lineMaterial = new mod.LineBasicMaterial({
					color: new mod.Color(field.color),
					transparent: true,
					opacity: field.opacity,
					depthWrite: false
				});
				material = lineMaterial;
				mesh = new mod.LineSegments(geometry, lineMaterial);
			} else {
				const size =
					field.particleKind === 'snowfall' ? 0.58 : field.particleKind === 'drifting_leaves' ? 0.74 : 0.52;
				const pointMaterial = new mod.PointsMaterial({
					color: new mod.Color(field.color),
					size,
					transparent: true,
					opacity: field.opacity,
					depthWrite: false,
					sizeAttenuation: true
				});
				material = pointMaterial;
				mesh = new mod.Points(geometry, pointMaterial);
			}
			mesh.frustumCulled = false;
			mesh.renderOrder = 9;
			mesh.visible = false;
			mesh.userData = { kind: 'weather', season, evidenced: false };
			seasonGroup.add(mesh);
			precipitationMeshes.push({ mesh, field, geometry, material, positions });
		}
		const springProfile = resolveSeasonProfile('spring');
		const centroid = waterCentroidWorld(grids, layout);
		const baseRadius = Math.max(2.6, Math.min(layout.sceneWidth, layout.sceneHeight) * 0.036);
		for (const spec of buildRippleSpecs(springProfile, baseRadius)) {
			const geometry = new mod.RingGeometry(spec.radius, spec.radius + spec.ringWidth, 48);
			const material = new mod.MeshBasicMaterial({
				color: new mod.Color(springProfile.particles.color),
				transparent: true,
				opacity: spec.opacity,
				side: mod.DoubleSide,
				depthWrite: false
			});
			const mesh = new mod.Mesh(geometry, material);
			mesh.rotation.x = -Math.PI / 2;
			mesh.position.set(centroid.x, 0.09, centroid.z);
			mesh.renderOrder = 5;
			mesh.visible = false;
			mesh.userData = { kind: 'ripple', evidenced: false };
			seasonGroup.add(mesh);
			rippleMeshes.push({ mesh, material, spec, geometry });
		}
		const winterProfile = resolveSeasonProfile('winter');
		const iceBuffers = buildIceRimBuffers(grids, layout, winterProfile);
		if (iceBuffers.cellCount > 0) {
			iceRimGeometry = new mod.BufferGeometry();
			iceRimGeometry.setAttribute('position', new mod.BufferAttribute(iceBuffers.positions, 3));
			iceRimGeometry.setIndex(new mod.BufferAttribute(iceBuffers.indices, 1));
			iceRimGeometry.computeVertexNormals();
			iceRimMaterial = new mod.MeshBasicMaterial({
				color: new mod.Color(winterProfile.ice_rim.color ?? '#DFF2FC'),
				transparent: true,
				opacity: winterProfile.ice_rim.opacity,
				side: mod.DoubleSide,
				depthWrite: false
			});
			iceRimMesh = new mod.Mesh(iceRimGeometry, iceRimMaterial);
			iceRimMesh.renderOrder = 4;
			iceRimMesh.visible = false;
			iceRimMesh.userData = { kind: 'ice-rim', evidenced: false, cellCount: iceBuffers.cellCount };
			seasonGroup.add(iceRimMesh);
		}
		const wing = buildTaperedWingGeometryBuffers(1);
		flockGeometry = new mod.BufferGeometry();
		flockGeometry.setAttribute('position', new mod.BufferAttribute(wing.positions, 3));
		flockGeometry.computeVertexNormals();
		flockMaterial = new mod.MeshBasicMaterial({
			color: new mod.Color('#FFF3D4'),
			side: mod.DoubleSide,
			transparent: true,
			opacity: 0.96,
			depthWrite: false
		});
		flockMesh = new mod.InstancedMesh(flockGeometry, flockMaterial, TWIN_MAX_FLOCK_BIRDS);
		flockMesh.instanceMatrix.setUsage(mod.DynamicDrawUsage);
		flockMesh.frustumCulled = false;
		flockMesh.renderOrder = 8;
		flockMesh.count = 0;
		flockMesh.visible = false;
		flockMesh.userData = { kind: 'season-flock', evidenced: false };
		seasonGroup.add(flockMesh);
	}

	function updateSeasonMotion(timeSeconds: number): void {
		const mod = THREE.mod;
		const area = seasonArea;
		if (!mod || !area) return;
		const profile = resolveSeasonProfile(currentSeason);
		for (const entry of precipitationMeshes) {
			if (!entry.mesh.visible) continue;
			writePrecipitationPositions(entry.field, timeSeconds, area, entry.positions);
			const attr = entry.geometry.getAttribute('position') as ThreeTypes.BufferAttribute;
			attr.needsUpdate = true;
		}
		if (profile.surface_ripples?.enabled) {
			for (const entry of rippleMeshes) {
				const pulse = ripplePulse(timeSeconds, entry.spec.phase);
				entry.mesh.scale.setScalar(pulse.scale);
				entry.material.opacity = entry.spec.opacity * pulse.opacity;
			}
		}
		if (flockMesh && flockMesh.visible && camera) {
			const specs = buildFlockBirdSpecs(profile);
			if (specs.length > 0) {
				writeFlockBirdTransforms(profile, area, timeSeconds, flockTransforms);
				const matrix = new mod.Matrix4();
				const position = new mod.Vector3();
				const quaternion = new mod.Quaternion();
				const rollQuat = new mod.Quaternion();
				const scale = new mod.Vector3();
				const zAxis = new mod.Vector3(0, 0, 1);
				for (let i = 0; i < specs.length; i += 1) {
					const offset = i * TWIN_FLOCK_TRANSFORM_STRIDE;
					position.set(flockTransforms[offset], flockTransforms[offset + 1], flockTransforms[offset + 2]);
					const birdScale = flockTransforms[offset + 3];
					scale.set(birdScale, birdScale, birdScale);
					rollQuat.setFromAxisAngle(zAxis, flockTransforms[offset + 4]);
					quaternion.copy(camera.quaternion).multiply(rollQuat);
					matrix.compose(position, quaternion, scale);
					flockMesh.setMatrixAt(i, matrix);
				}
				flockMesh.count = specs.length;
				flockMesh.instanceMatrix.needsUpdate = true;
			}
		}
	}

	function applySeasonVisuals(seasonInput: string): void {
		const mod = THREE.mod;
		if (!mod) return;
		const profile = resolveSeasonProfile(seasonInput);
		const season = seasonInput as TwinSeason;
		if (seasonInitialized && currentSeason !== season) seasonSwitchCount += 1;
		seasonInitialized = true;
		currentSeason = season;
		activeSeasonState = season;
		if (hemiLight) {
			hemiLight.color.set(profile.lighting.hemi_sky);
			hemiLight.groundColor.set(profile.lighting.hemi_ground);
			hemiLight.intensity = profile.lighting.hemi_intensity;
		}
		if (sunLight) {
			sunLight.color.set(profile.lighting.sun_hex);
			sunLight.intensity = profile.lighting.sun_intensity;
			sunLight.position.set(
				profile.lighting.sun_pos[0],
				profile.lighting.sun_pos[1],
				profile.lighting.sun_pos[2]
			);
		}
		const terrainCellCount = grids.width * grids.height;
		if (
			terrainMesh &&
			terrainBaseColors &&
			terrainBaseColors.length === terrainCellCount * 4
		) {
			const attr = terrainMesh.geometry.getAttribute('color') as ThreeTypes.BufferAttribute | undefined;
			if (attr && attr.array.length === terrainCellCount * 4) {
				writeSeasonTerrainColors(terrainBaseColors, grids, profile, attr.array as Float32Array);
				attr.needsUpdate = true;
			}
		}
		if (waterMesh) {
			const material = waterMesh.material as ThreeTypes.MeshPhongMaterial;
			material.specular.set(profile.water_specular_hex ?? '#c8fbf7');
			material.shininess = profile.water_specular_hex ? 96 : 48;
		}
		applyAtmosphere();
		const palette = seasonAmbientPalette(profile);
		for (const entry of ambientMeshes) {
			const material = entry.mesh.material as ThreeTypes.MeshLambertMaterial;
			if (entry.role === 'fixed') continue;
			const color = palette[entry.role as keyof typeof palette];
			if (color) material.color.set(color);
		}
		for (const entry of precipitationMeshes) {
			entry.mesh.visible = entry.field.particleKind === profile.particles.kind;
		}
		for (const entry of rippleMeshes) {
			entry.mesh.visible = Boolean(profile.surface_ripples?.enabled);
		}
		if (iceRimMesh && iceRimMaterial) {
			iceRimMesh.visible = Boolean(profile.ice_rim.enabled);
			iceRimMaterial.color.set(profile.ice_rim.color ?? '#DFF2FC');
			iceRimMaterial.opacity = profile.ice_rim.opacity;
		}
		if (flockMesh && flockMaterial) {
			const specs = buildFlockBirdSpecs(profile);
			flockMesh.count = specs.length;
			flockMesh.visible = specs.length > 0;
			flockMaterial.color.set(
				profile.birds.mode === 'spring_arrival'
					? '#F2E7C6'
					: profile.birds.mode === 'summer_glide'
						? '#FFF3D4'
						: '#F2DAB0'
			);
		}
		updateSeasonMotion(motionTime / 1000);
		updateEntityDynamic();
		scheduleRender();
	}

	async function buildTwinStaticBuffersChunked(): Promise<
		Pick<TwinSceneBuffers, 'terrain' | 'contours' | 'cutaway'>
	> {
		const snapshotBundle = bundle;
		const snapshotGrids = grids;
		const snapshotLayout = layout;
		const snapshotPreset = preset;
		const terrain = buildTerrainBuffers(
			snapshotBundle,
			snapshotGrids,
			snapshotLayout,
			snapshotPreset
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
			snapshotPreset,
			effectiveWaterDeltaM() * snapshotLayout.verticalScale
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
		terrainBaseColors = new Float32Array(buffers.terrain.colors);
		terrainGeometryId = terrainGeometry.uuid;
		terrainBuildCount += 1;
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
		if (cutawayMesh) {
			const oldCutawayGeometry = cutawayMesh.geometry;
			const newCutawayGeometry = buildGeometryFromBuffers(
				buildCutawayBuffers(
					bundle,
					grids,
					layout,
					preset,
					effectiveWaterDeltaM() * layout.verticalScale
				),
				true
			);
			cutawayMesh.geometry = newCutawayGeometry;
			const geometryIndex = sceneGeometries.indexOf(oldCutawayGeometry);
			if (geometryIndex >= 0) sceneGeometries[geometryIndex] = newCutawayGeometry;
			else sceneGeometries.push(newCutawayGeometry);
			oldCutawayGeometry.dispose();
		}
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

	function observedMaxDepthM(): number | null {
		const observations = bundle.bathymetry.depth_observations ?? [];
		let maxObserved: number | null = null;
		for (const observation of observations) {
			const value = Number(observation.value_m);
			if (Number.isFinite(value) && value > 0) {
				maxObserved = maxObserved == null ? value : Math.max(maxObserved, value);
			}
		}
		const cited = bundle.bathymetry.depth_divergence?.cited_max_depth_m;
		if (maxObserved == null && typeof cited === 'number' && Number.isFinite(cited) && cited > 0) {
			return cited;
		}
		return maxObserved;
	}

	function emitBriefingAnchors(): void {
		if (!onBriefingAnchors) return;
		if (!camera || !canvasEl || !THREE.mod) {
			onBriefingAnchors([]);
			return;
		}
		const mod = THREE.mod;
		const activeCamera = camera;
		const rect = canvasEl.getBoundingClientRect();
		if (rect.width <= 0 || rect.height <= 0) {
			onBriefingAnchors([]);
			return;
		}
		const project = (x: number, y: number, z: number): { x: number; y: number } | null => {
			const v = new mod.Vector3(x, y, z).project(activeCamera);
			if (!Number.isFinite(v.x) || !Number.isFinite(v.y) || !Number.isFinite(v.z)) return null;
			if (v.z < -1 || v.z > 1) return null;
			return {
				x: rect.left + (v.x * 0.5 + 0.5) * rect.width,
				y: rect.top + (-v.y * 0.5 + 0.5) * rect.height
			};
		};
		const anchors: TwinSceneAnchor[] = [];
		const push = (
			id: string,
			kind: 'obs' | 'mod',
			x: number,
			y: number,
			z: number
		): void => {
			const point = project(x, y, z);
			if (point) anchors.push({ id, kind, x: point.x, y: point.y });
		};
		push('elev', 'obs', 0, 0, 0);
		if (hasBathymetry) {
			push('max_depth_model', 'mod', 0, -layout.maxDepthM * layout.verticalScale, 0);
			const obsDepth = observedMaxDepthM();
			if (obsDepth != null) {
				push('max_depth_obs', 'obs', 0, -obsDepth * layout.verticalScale, 0);
			}
		}
		const evidenceIdsByEntity = new Map<string, number>();
		const sourceCountByEntity = new Map<string, number>();
		for (const item of bundle.entities.items) {
			if (item.evidence_gate && item.evidence_gate.passed !== true) continue;
			const evidenceIds = item.evidence_gate?.evidence_ids?.length ?? 0;
			const sourceIds = new Set([
				...(item.evidence_gate?.evidence_ids ?? []),
				...(item.provenance_ids ?? [])
			]);
			evidenceIdsByEntity.set(
				item.canonical_id,
				Math.max(evidenceIdsByEntity.get(item.canonical_id) ?? 0, evidenceIds)
			);
			sourceCountByEntity.set(
				item.canonical_id,
				Math.max(sourceCountByEntity.get(item.canonical_id) ?? 0, sourceIds.size)
			);
		}
		const anchorScore = (id: string): number => {
			const ws = workshopById.get(id);
			const gated = ws?.evidence_policy === 'evidence_gated' || ws?.evidence_required ? 500 : 0;
			return gated + (evidenceIdsByEntity.get(id) ?? 0) * 100 + (sourceCountByEntity.get(id) ?? 0) * 10;
		};
		const entityCandidates = [...entityFirstPositions.entries()]
			.filter(([id]) => {
				const ws = workshopById.get(id);
				if (!ws) return false;
				const gated = ws.evidence_policy === 'evidence_gated' || ws.evidence_required;
				return gated || (evidenceIdsByEntity.get(id) ?? 0) > 0;
			})
			.sort((a, b) => {
				const scoreDiff = anchorScore(b[0]) - anchorScore(a[0]);
				if (scoreDiff !== 0) return scoreDiff;
				return a[0].localeCompare(b[0]);
			})
			.slice(0, 2);
		for (const [id, position] of entityCandidates) {
			push(`entity:${id}`, 'obs', position[0], position[1] + haloBaseScale * 0.35, position[2]);
		}
		onBriefingAnchors(anchors);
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
			if (!entityVisibleInSeason(group.workshop, currentSeason)) continue;
			const first = group.placements[0];
			if (first) entityFirstPositions.set(String(group.canonicalId), [...first.position]);
		}
		for (const entry of entityMeshes) {
			const group = byId.get(entry.canonicalId);
			if (!group || !entityVisibleInSeason(group.workshop, currentSeason)) {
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
		emitBriefingAnchors();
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
		interactionHint = tIn($locale, 'stage.pausedScene');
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
		if (!reducedMotion && !motionPaused && !offscreenPaused && !pausedByView) startMotionLoop();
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
			hemiLight = hemi;
			const sun = new mod.DirectionalLight(0xfff3da, 2.45);
			sun.position.set(-68, 108, 52);
			scene.add(sun);
			sunLight = sun;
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
			buildSeasonEffects();
			updateWaterAndSlice();
			updateEntityDynamic();
			updateCameraAspect();
			currentSeason = (assembly?.season ?? 'spring') as TwinSeason;
			applySeasonVisuals(currentSeason);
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
			applySchedulerAction({ type: 'data-view', value: pausedByView });
			applySchedulerAction({ type: 'animating', value: !motionPaused && !reducedMotion && !pausedByView });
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
		sceneRebuildInFlight = true;
		let buffers: Awaited<ReturnType<typeof buildTwinStaticBuffersChunked>>;
		try {
			buffers = await buildTwinStaticBuffersChunked();
		} finally {
			if (seq === rebuildSeq) sceneRebuildInFlight = false;
		}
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
		buildSeasonEffects();
		updateWaterAndSlice();
		updateEntityDynamic();
		updateAmbientMotion(motionTime / 1000);
		currentSeason = (assembly?.season ?? 'spring') as TwinSeason;
		applySeasonVisuals(currentSeason);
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
		if (!reducedMotion && !motionPaused && !offscreenPaused && !pausedByView) startMotionLoop();
	}

	function startMotionLoop(): void {
		applySchedulerAction({ type: 'animating', value: true });
		if (
			reducedMotion ||
			motionPaused ||
			pausedByView ||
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
			errorKey = 'stage.error2dCanvas';
			errorMessage = '';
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
			waterDeltaM: effectiveWaterDeltaM(),
			locale: $locale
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
		onEvidence(buildEntityRequest(bundle, item, workshopEntity, $locale));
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
		}
	}

	$effect(() => {
		const currentBundle = bundle;
		const currentGrids = grids;
		const currentWorkshop = workshop;
		const currentPalettes = palettes;
		const name = activePresetName;
		void currentGrids;
		void currentWorkshop;
		void currentPalettes;
		void name;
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
		const seasonKey = assembly?.season ?? 'spring';
		void seasonKey;
		if (!ready || renderMode !== 'webgl') return;
		if (webglLifecycle !== 'live' || contextLost || sceneRebuildInFlight) return;
		untrack(() => {
			applySeasonVisuals(seasonKey);
		});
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

	$effect(() => {
		const paused = pausedByView;
		if (!ready) return;
		applySchedulerAction({ type: 'data-view', value: paused });
		if (paused) {
			stopMotionLoop();
		} else if (!reducedMotion && !motionPaused && !offscreenPaused) {
			startMotionLoop();
		}
		scheduleRender();
	});

	$effect(() => {
		const paused = motionPaused;
		if (!ready) return;
		applySchedulerAction({ type: 'paused', value: paused });
		if (paused) {
			stopMotionLoop();
			scheduleRender();
		} else if (!reducedMotion && !offscreenPaused && !pausedByView) {
			startMotionLoop();
		}
	});

	$effect(() => {
		void selectedId;
		if (!ready) return;
		applyAffordanceHighlight();
	});

	$effect(() => {
		void $locale;
		if (THREE.mod) updateHotspotPins();
	});

	onMount(() => {
		onRegisterControls?.({ zoomBy, orbitBy, resetCamera });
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
				motionTime = 0;
				if (renderMode === 'webgl' && webglLifecycle === 'live') {
					updateSeasonMotion(0);
				}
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
					if (error instanceof Error) {
						errorMessage = error.message;
						errorKey = null;
					} else {
						errorKey = 'stage.errorScene';
						errorMessage = '';
					}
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

</script>

<section
	class="twin-root nv-root twin-stage"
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
	data-workspace-paused={pausedByView ? 'true' : 'false'}
	data-season={activeSeasonState}
	data-weather-kind={activeSeasonProfile.particles.kind}
	data-weather-particles={activeSeasonProfile.particles.count}
	data-snowline={activeSeasonProfile.snowline?.enabled ? 'on' : 'off'}
	data-ice-rim={activeSeasonProfile.ice_rim.enabled ? 'on' : 'off'}
	data-foliage-hex={activeSeasonProfile.foliage_blend.hex}
	data-flock-birds={activeSeasonProfile.birds.flock_count * activeSeasonProfile.birds.birds_per_flock}
	data-terrain-builds={terrainBuildCount}
	data-terrain-geometry-id={terrainGeometryId}
	data-season-switches={seasonSwitchCount}
>
	<div class="twin-stage-wrap">
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
		<div
			class="twin-canvas-frame"
			bind:this={frameEl}
			role="application"
			aria-label={formatMessage('stage.frameAria', $locale, { name: $locale === 'en' ? (bundle.name_en ?? bundle.name) : bundle.name })}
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
				aria-label={messages['stage.hotspotsAria']}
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
							aria-label={formatMessage('stage.openPinEvidence', $locale, { label: pin.label })}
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
				aria-label={messages['stage.tooltipAria']}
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
						<span class="tt-hint">{messages['stage.tooltipHint']}</span>
						<button
							type="button"
							class="tt-cta"
							data-testid="twin-tooltip-cta"
							onclick={openTooltipTarget}
						>{messages['stage.openEvidence']}</button>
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
						<b>{messages['stage.archetypeChip']}</b> {archetypeLabel}{#if representationLabel} · {representationLabel}{/if}
					</span>
				{/if}
				{#if assembly}
					{@const SeasonIcon = SEASON_ICONS[assembly.season]}
					<span class="twin-chip" data-testid="twin-stage-season">
						<b>{messages['stage.seasonChip']}</b> <SeasonIcon size={12} strokeWidth={1.75} aria-hidden="true" />
						{twinSeasonLabel(stageSeason, $locale)}
					</span>
				{/if}
				<span class="twin-chip"><b>{messages['stage.contourInterval']}</b> {bundle.contour_interval_m} m</span>
				<span class="twin-chip"><b>{messages['stage.heightScale']}</b> ×{layout.verticalExaggeration.toFixed(1)}</span>
				<span class="twin-chip"><b>{messages['stage.waterSurface']}</b> {Math.round(grids.waterElevationM)} m</span>
				{#if !hasBathymetry}
					<span class="twin-chip" data-testid="twin-no-bathymetry-chip"><b>{messages['stage.depthChip']}</b>: {messages['stage.noBathymetryChip']}</span>
				{/if}
			</div>
			{#if renderMode === 'fallback'}
				<p class="twin-fallback-note" role="status" data-testid="twin-fallback-note">
					{messages['stage.fallbackNote']}
				</p>
			{/if}
			{#if renderMode === 'error'}
				<p class="twin-error" role="alert" data-testid="twin-error">{displayError}</p>
			{/if}
			{#if renderMode === 'webgl'}
				<p class="twin-overlay-hint nv-mono">
					{messages['stage.overlayHint']}
				</p>
			{/if}
		</div>

	</div>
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
</style>
