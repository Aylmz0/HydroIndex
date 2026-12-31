/**
 * Canonical 64 Workshop entity names and short descriptions in TR and EN.
 *
 * TR values are sourced from `static/entity-workshop/entity-atlas-v4.json`
 * (read-only; the atlas JSON and WebP stay byte-identical). EN values are
 * hand-authored natural scientific translations. `CanonicalEntityId` is derived
 * from the TR map and the EN map uses `satisfies Record<CanonicalEntityId, ...>`,
 * so a missing or extra entity is a compile error.
 */

import type { Locale } from './dictionary.ts';

export interface EntityTranslation {
	readonly name: string;
	readonly shortDescription: string;
}

export const ENTITY_TR = {
	'flora_pinus_nigra': {
		name: 'Anadolu Karaçamı',
		shortDescription: 'Yüksek göl ve baraj yamaçlarına serin gölge veren dayanıklı Anadolu karaçamı.'
	},
	'flora_cedrus_libani': {
		name: 'Toros Sediri',
		shortDescription: 'Geniş katmanlı dallarıyla Toros ve dağ havzalarını çerçeveleyen görkemli sedir ağacı.'
	},
	'flora_steppe_shrub': {
		name: 'Anadolu Bozkır Geveni',
		shortDescription: 'Rüzgarlı ve kurak iç havza kıyılarını örten alçak bozkır çalısı.'
	},
	'flora_riparian_willow': {
		name: 'Kıyı Söğüdü / Kavak',
		shortDescription: 'Tatlı su kıyılarına sarkarak gölge ve kuşlara barınak sağlayan kıyı söğüdü.'
	},
	'flora_reedbed': {
		name: 'Kıyı Sazlığı ve Kamışlık',
		shortDescription: 'Sığ sularda suyu süzen ve su kuşlarına yuva olan sık kamışlık şeridi.'
	},
	'flora_halophyte': {
		name: 'Tuzcul Deniz Börülcesi',
		shortDescription: 'Tuzlu ve sodalı kıyılarda yaşayabilen, kızılımsı dokulu dayanıklı kıyı bitkisi.'
	},
	'flora_riparian_gallery': {
		name: 'Akarsu Galeri Ormanı',
		shortDescription: 'Akarsu vadileri boyunca yeşil koridor oluşturan kavak ve çınar birlikteliği.'
	},
	'flora_water_lily': {
		name: 'Nilüfer / Su Üstü Makrofiti',
		shortDescription: 'Sakin sulak alan yüzeyinde geniş yapraklarıyla çiçek açan beyaz nilüfer kümesi.'
	},
	'flora_alpine_meadow': {
		name: 'Yüksek Yayla Çayırı',
		shortDescription: 'Dağ göllerinin çevresini saran, mavi ve sarı kır çiçekleriyle benekli serin yayla örtüsü.'
	},
	'flora_mediterranean_maquis': {
		name: 'Akdeniz Makisi',
		shortDescription: 'Güneşli kıyı yamaçlarına yayılan yabani zeytin ve kekik kokulu sık çalı öbeği.'
	},
	'flora_sedge_tussock': {
		name: 'Kıyı Kındıra Kümesi',
		shortDescription: 'Islak kıyı kenarında fıskiye gibi açılan ince ve dayanıklı saz öbeği.'
	},
	'flora_autumn_poplar': {
		name: 'Sonbahar Kavağı',
		shortDescription: 'Serinleyen sonbahar havasında altın sarısı ve bakır tonlarına bürünen kıyı kavakları.'
	},
	'geo_volcanic_basalt': {
		name: 'Volkanik Bazalt Kayalığı',
		shortDescription: 'Volkanik dağ havzalarının koyu ve köşeli sütunsu bazalt kayalığı.'
	},
	'geo_karst_limestone': {
		name: 'Karstik Kireçtaşı Çıkıntısı',
		shortDescription: 'Yağmur ve dalga izleriyle katmanlanmış açık gri kireçtaşı çıkıntısı.'
	},
	'geo_hydromagnesite_shelf': {
		name: 'Beyaz Kıyı Mineral Rafı',
		shortDescription: 'Berrak karstik göl kıyısında basamaklanan parlak beyaz mineral rafı.'
	},
	'geo_microbialite_tower': {
		name: 'Sualtı Mikrobiyalit Kulesi',
		shortDescription: 'Sodalı suların derinliğinde yükselmiş doğal kireçtaşı mikrobiyalit kulesi.'
	},
	'geo_salt_crust': {
		name: 'Tuz Poligon Kabuğu',
		shortDescription: 'Yaz buharlaşmasıyla çokgen desenlere ayrılan pembe-beyaz tuz kabuğu.'
	},
	'geo_canyon_wall': {
		name: 'Vadi Yamacı / Kanyon Kayalığı',
		shortDescription: 'Baraj gölleri ve dar nehir vadilerini çevreleyen yüksek kanyon kayalığı.'
	},
	'geo_alluvial_bar': {
		name: 'Alüvyal Çakıl ve Kum Adacığı',
		shortDescription: 'Akarsuyun taşıdığı çakıl ve kumların birikmesiyle oluşan sığ nehir adacığı.'
	},
	'geo_coastal_cliff': {
		name: 'Kıyı Falezi / Kayalık Burun',
		shortDescription: 'Dalgaların oyduğu mağara izli ve köpüklü deniz kıyısı falezi.'
	},
	'struct_dam_crest': {
		name: 'Baraj Gövdesi ve Dolusavak',
		shortDescription: 'Vadi suyunu tutarak baraj gölü oluşturan kavisli beton ve taş dolgu gövde.'
	},
	'geo_mountain_ridge': {
		name: 'Uzak Dağ Sırtı',
		shortDescription: 'Göl veya vadinin ufuk çizgisini derinleştiren puslu Anadolu dağ silsilesi.'
	},
	'geo_delta_mudflat': {
		name: 'Delta Çamur Düzlüğü',
		shortDescription: 'Nehrin denizle veya gölle buluştuğu yerde açılan ıslak ve sığ alüvyon ağı.'
	},
	'struct_wooden_pier': {
		name: 'Ahşap İskele',
		shortDescription: 'Ziyaretçileri suyun sakin kenarına taşıyan yıpranmış ahşap gözlem iskelesi.'
	},
	'aqua_macrophyte': {
		name: 'Batık Su Bitkisi Yatağı',
		shortDescription: 'Güneş ışığının ulaştığı sığ tabanda salınan oksijen üretici su bitkileri.'
	},
	'aqua_littoral_cobble': {
		name: 'Kıyı Çakıl ve Taş Tabanı',
		shortDescription: 'Su hareketiyle yuvarlanmış doğal kıyı çakılları ve yosunlu taş taban.'
	},
	'aqua_pelagic_shimmer': {
		name: 'Pelajik Yüzey Işıltısı / Akıntı İzi',
		shortDescription: 'Açık su yüzeyinde ışığı ve hafif akıntıyı gösteren yumuşak halka yansımaları.'
	},
	'aqua_seagrass_posidonia': {
		name: 'Deniz Çayırı (Posidonia / Zostera)',
		shortDescription: 'Temiz deniz kıyılarının akciğeri sayılan şerit yapraklı deniz çayırı.'
	},
	'aqua_benthic_sand_silt': {
		name: 'Kumlu Göl Tabanı',
		shortDescription: 'Sığ sularda dalga izleriyle şekillenmiş ince kumlu ve kabuklu taban katmanı.'
	},
	'aqua_spring_bubbles': {
		name: 'Dip Kaynağı Kabarcıkları',
		shortDescription: 'Karstik tabandan yüzeye doğru yükselen taze kaynak suyu ve hava kabarcıkları.'
	},
	'aqua_submerged_reef': {
		name: 'Batık Kaya Resifi',
		shortDescription: 'Balıklara saklanma alanı sunan, su altında kalmış yosunlu kaya kümesi.'
	},
	'aqua_algal_tint': {
		name: 'Su İçi Alg Bulutu',
		shortDescription: 'Sıcak mevsimde besin artışı olan suları gösteren yumuşak yeşil-zeytin su perdesi.'
	},
	'fauna_pearl_mullet': {
		name: 'İnci Kefali',
		shortDescription: 'Sodalı sulara uyum sağlamış, sürü halinde yüzen endemik inci kefali.'
	},
	'fauna_freshwater_fish': {
		name: 'Tatlı Su Balığı',
		shortDescription: 'Tatlı su göl ve nehirlerinde kayıtlı türlere göre görülen balık topluluğu.'
	},
	'fauna_endemic_killifish': {
		name: 'Endemik Dişli Sazancık',
		shortDescription: 'Gümüş çizgili küçük gövdesiyle Anadolu kaynaklarında yaşayan nadir dişli sazancık.'
	},
	'fauna_crayfish': {
		name: 'Tatlı Su İstakozu (Kerevit)',
		shortDescription: 'Temiz ve taşlık dip sularında gezinen doğal tatlı su kereviti.'
	},
	'fauna_marine_fish_school': {
		name: 'Deniz Balığı Sürüsü',
		shortDescription: 'Berrak kıyı sularında birlikte dönen parıltılı küçük deniz balıkları.'
	},
	'fauna_pelagic_jellyfish': {
		name: 'Deniz Anası',
		shortDescription: 'Açık sularda yarı saydam çanıyla sakince süzülen deniz anası.'
	},
	'fauna_waterfowl_flamingo': {
		name: 'Allı Turna (Flamingo)',
		shortDescription: 'Sığ ve tuzlu göllerde beslenen, ince bacaklı pembe allı turna (flamingo).'
	},
	'fauna_wetland_pelican': {
		name: 'Tepeli Pelikan',
		shortDescription: 'Geniş gagasıyla sulak alanlarda süzülen, korunması gereken tepeli pelikan.'
	},
	'fauna_marine_seabird': {
		name: 'Deniz Kuşu / Martı',
		shortDescription: 'Kıyı falezleri ve açık deniz üzerinde süzülen gümüşi martı sürüsü.'
	},
	'fauna_heron_stork': {
		name: 'Balıkçıl',
		shortDescription: 'Sığ sazlıkta kıpırdamadan avını gözleyen uzun bacaklı zarif gri balıkçıl.'
	},
	'fauna_wild_duck': {
		name: 'Yaban Ördeği',
		shortDescription: 'Durgun kıyılarda halkalar bırakarak yüzen yeşil başlı yaban ördeği çifti.'
	},
	'fauna_kingfisher': {
		name: 'Yalıçapkını',
		shortDescription: 'Berrak dereler üzerinde parlak turkuaz kanatlarıyla parlayan küçük yalıçapkını.'
	},
	'fauna_coastal_tern': {
		name: 'Deniz Kırlangıcı (Sumru)',
		shortDescription: 'Çatal kuyruğu ve kara başlığıyla su üzerinde çevikçe süzülen beyaz sumru.'
	},
	'fauna_soaring_raptor': {
		name: 'Yırtıcı Kuş (Kartal)',
		shortDescription: 'Kanyon ve dağ sırtlarının sıcak hava akımında geniş kanatlarıyla dönen kartal.'
	},
	'fauna_riparian_frog': {
		name: 'Su Kurbağası',
		shortDescription: 'Islak kıyı taşlarında güneşlenen parlak yeşil Anadolu su kurbağası.'
	},
	'fauna_freshwater_turtle': {
		name: 'Tatlı Su Kaplumbağası',
		shortDescription: 'Yarı batık yosunlu kütük üzerinde ısınan sakin tatlı su kaplumbağası.'
	},
	'atmo_spring_bloom_mist': {
		name: 'İlkbahar Çiçek Sisi',
		shortDescription: 'Taze bahar sabahlarında su üzerinde süzülen hafif çiçek poleni ve sabah buğusu.'
	},
	'atmo_summer_haze': {
		name: 'Yaz Güneş Pususu',
		shortDescription: 'Sıcak yaz günlerinde ufuktan yükselen yumuşak altın ışık ve buharlaşma perdesi.'
	},
	'atmo_autumn_flock_glow': {
		name: 'Sonbahar Göç Sürüsü',
		shortDescription: 'Kehribar sonbahar ışığında V düzeninde uzaklaşan göçmen kuş sürüsü.'
	},
	'atmo_winter_snow_ice': {
		name: 'Kış Kar Sırtı ve Buz',
		shortDescription: 'Soğuk kış aylarında kıyıda oluşan ince buz kenarı ve gümüşi kar sisi.'
	},
	'atmo_clear_sunbeam': {
		name: 'Açık Hava Güneş Işını',
		shortDescription: 'Berrak gökyüzünden su yüzeyine sakin bir açıyla inen doğal gün ışığı huzmeleri.'
	},
	'atmo_breeze_ripples': {
		name: 'Hafif Esinti İzleri',
		shortDescription: 'Açık su ve sazlık üzerinde yön gösteren sakin rüzgar akış çizgileri.'
	},
	'atmo_overcast_cloud': {
		name: 'Parçalı Bulut',
		shortDescription: 'Suyun üzerindeki ışığı yumuşatan katmanlı gri-mavi gökyüzü bulut kümesi.'
	},
	'atmo_mountain_mist': {
		name: 'Dağ Sisi',
		shortDescription: 'Vadi tabanında ve yüksek dağ göllerinin eteğinde ağır ağır kayan serin sis tabakası.'
	},
	'fauna_water_buffalo': {
		name: 'Anadolu Mandası',
		shortDescription: 'Sulak alan çayırlarında dolaşan, geriye kıvrık güçlü boynuzlu yerli manda.'
	},
	'fauna_abant_trout': {
		name: 'Abant Alabalığı',
		shortDescription: 'Soğuk dağ göllerinde yaşayan, kehribar halkalı benekleriyle tanınan endemik alabalık.'
	},
	'fauna_black_sea_dolphin': {
		name: 'Afalina / Karadeniz Yunusu',
		shortDescription: 'Açık deniz ve boğaz geçişlerinde süzülen, kavisli sırt yüzgeçli deniz memelisi.'
	},
	'fauna_otter': {
		name: 'Su Samuru',
		shortDescription: 'Temiz akarsu, göl ve baraj kıyılarında yaşayan parlak postlu kıyı memelisi.'
	},
	'geo_thermal_vent': {
		name: 'Sualtı Termal Kaynağı',
		shortDescription: 'Volkanik ve karstik göl tabanından yükselen mineral kabuklu sıcak su bacası.'
	},
	'geo_karst_sinkhole': {
		name: 'Karstik Düden / Obruk',
		shortDescription: 'Katmanlı kireçtaşı içinde derin turkuaz su barındıran karakteristik karst çöküntüsü.'
	},
	'struct_bird_tower': {
		name: 'Kuş Gözlem Kulesi',
		shortDescription: 'Sulak alan ve göl kenarında yer alan ahşap kazıklı gözlem kulesi yapısı.'
	},
	'struct_hydro_station': {
		name: 'Hidrometri İstasyonu',
		shortDescription: 'Su seviyesi eşeli ve güneş panelli ölçüm kabini içeren kıyı izleme istasyonu.'
	},
} as const;

export type CanonicalEntityId = keyof typeof ENTITY_TR;

type EntityDictionary = { readonly [K in CanonicalEntityId]: EntityTranslation };

export const ENTITY_EN = {
	'flora_pinus_nigra': {
		name: 'Anatolian Black Pine',
		shortDescription: 'A hardy Anatolian black pine casting cool shade over high lake and reservoir slopes.'
	},
	'flora_cedrus_libani': {
		name: 'Taurus Cedar',
		shortDescription: 'A majestic cedar whose broad, layered boughs frame the Taurus Mountains and high mountain basins.'
	},
	'flora_steppe_shrub': {
		name: 'Anatolian Steppe Milkvetch',
		shortDescription: 'Low steppe scrub blanketing wind-swept, arid interior lake shores.'
	},
	'flora_riparian_willow': {
		name: 'Riparian Willow / Poplar',
		shortDescription: 'Riparian willows arching over freshwater shores, offering shade and shelter for birds.'
	},
	'flora_reedbed': {
		name: 'Shoreline Reed Bed',
		shortDescription: 'Dense belts of reeds that filter shallow water and shelter nesting waterbirds.'
	},
	'flora_halophyte': {
		name: 'Salt-tolerant Glasswort',
		shortDescription: 'A hardy coastal halophyte with reddish stems that thrives on saline and soda-rich shores.'
	},
	'flora_riparian_gallery': {
		name: 'Riverine Gallery Forest',
		shortDescription: 'Poplar and plane tree stands forming green corridors along river valleys.'
	},
	'flora_water_lily': {
		name: 'Water Lily / Floating Macrophyte',
		shortDescription: 'Clusters of white water lilies flowering above broad leaves on calm wetland surfaces.'
	},
	'flora_alpine_meadow': {
		name: 'Highland Alpine Meadow',
		shortDescription: 'Cool upland turf studded with blue and yellow wildflowers around mountain lakes.'
	},
	'flora_mediterranean_maquis': {
		name: 'Mediterranean Maquis',
		shortDescription: 'Dense, aromatic scrub of wild olive and thyme spreading across sunlit coastal slopes.'
	},
	'flora_sedge_tussock': {
		name: 'Shoreline Sedge Tussock',
		shortDescription: 'Fine, resilient sedge tufts fanning out like fountains along wet shorelines.'
	},
	'flora_autumn_poplar': {
		name: 'Autumn Poplar',
		shortDescription: 'Riparian poplars turning gold and copper as autumn air cools.'
	},
	'geo_volcanic_basalt': {
		name: 'Volcanic Basalt Outcrop',
		shortDescription: 'Dark, angular columnar basalt outcrops of volcanic mountain basins.'
	},
	'geo_karst_limestone': {
		name: 'Karst Limestone Outcrop',
		shortDescription: 'Pale grey limestone ledges layered by centuries of rain and wave erosion.'
	},
	'geo_hydromagnesite_shelf': {
		name: 'White Hydromagnesite Shelf',
		shortDescription: 'Brilliant white mineral terraces stepping down to the clear shore of a karstic lake.'
	},
	'geo_microbialite_tower': {
		name: 'Submerged Microbialite Tower',
		shortDescription: 'Natural limestone microbialite towers rising from the depths of soda-rich waters.'
	},
	'geo_salt_crust': {
		name: 'Polygonal Salt Crust',
		shortDescription: 'Pinkish-white salt crust splitting into polygon patterns as summer evaporation proceeds.'
	},
	'geo_canyon_wall': {
		name: 'Valley Wall / Canyon Cliff',
		shortDescription: 'Towering canyon cliffs framing reservoir lakes and narrow river gorges.'
	},
	'geo_alluvial_bar': {
		name: 'Alluvial Gravel and Sand Bar',
		shortDescription: 'A shallow river bar built up from gravel and sand carried downstream.'
	},
	'geo_coastal_cliff': {
		name: 'Coastal Cliff / Rocky Headland',
		shortDescription: 'A sea cliff carved with wave-cut caves and fringed with breaking surf.'
	},
	'struct_dam_crest': {
		name: 'Dam Crest and Spillway',
		shortDescription: 'A curved concrete and rockfill dam impounding valley water to form a reservoir.'
	},
	'geo_mountain_ridge': {
		name: 'Distant Mountain Ridge',
		shortDescription: 'A hazy Anatolian mountain range deepening the horizon behind a lake or valley.'
	},
	'geo_delta_mudflat': {
		name: 'Delta Mudflat',
		shortDescription: 'A wet, shallow alluvial fan spreading where a river meets the sea or a lake.'
	},
	'struct_wooden_pier': {
		name: 'Wooden Pier',
		shortDescription: 'A weathered timber observation pier carrying visitors out over calm water.'
	},
	'aqua_macrophyte': {
		name: 'Submerged Macrophyte Bed',
		shortDescription: 'Oxygen-producing aquatic plants swaying on sunlit shallow lake beds.'
	},
	'aqua_littoral_cobble': {
		name: 'Shoreline Cobble and Stone Bed',
		shortDescription: 'Water-rounded shoreline cobbles and mossy stones forming the shallow bed.'
	},
	'aqua_pelagic_shimmer': {
		name: 'Open-Water Surface Shimmer / Current Trace',
		shortDescription: 'Soft circular reflections tracing light and gentle currents across open water.'
	},
	'aqua_seagrass_posidonia': {
		name: 'Seagrass (Posidonia / Zostera)',
		shortDescription: 'Ribbon-leaved seagrass meadows, the lungs of clean coastal seas.'
	},
	'aqua_benthic_sand_silt': {
		name: 'Sandy Lake Bed',
		shortDescription: 'A fine sandy, shelly bed layer shaped by wave ripples in shallow water.'
	},
	'aqua_spring_bubbles': {
		name: 'Submerged Spring Bubbles',
		shortDescription: 'Fresh spring water and air bubbles rising from a karstic lake bed.'
	},
	'aqua_submerged_reef': {
		name: 'Submerged Rock Reef',
		shortDescription: 'A cluster of mossy rocks beneath the surface offering fish shelter.'
	},
	'aqua_algal_tint': {
		name: 'Underwater Algal Bloom',
		shortDescription: 'A soft green-olive veil indicating nutrient-rich water in warm seasons.'
	},
	'fauna_pearl_mullet': {
		name: 'Lake Van Pearl Mullet',
		shortDescription: 'The endemic pearl mullet, adapted to soda-rich waters and swimming in schools.'
	},
	'fauna_freshwater_fish': {
		name: 'Freshwater Fish',
		shortDescription: 'Fish assemblage recorded in freshwater lakes and rivers according to documented species.'
	},
	'fauna_endemic_killifish': {
		name: 'Endemic Toothcarp',
		shortDescription: 'A rare, silver-striped Anatolian toothcarp living in springs and lake margins.'
	},
	'fauna_crayfish': {
		name: 'Freshwater Crayfish',
		shortDescription: 'A native freshwater crayfish foraging over clean, stony lake and river bottoms.'
	},
	'fauna_marine_fish_school': {
		name: 'Marine Fish School',
		shortDescription: 'Glittering small marine fish swirling together in clear coastal waters.'
	},
	'fauna_pelagic_jellyfish': {
		name: 'Open-Water Jellyfish',
		shortDescription: 'A jellyfish drifting calmly through open water with its translucent bell.'
	},
	'fauna_waterfowl_flamingo': {
		name: 'Greater Flamingo',
		shortDescription: 'Pink, long-legged greater flamingos feeding in shallow saline lakes.'
	},
	'fauna_wetland_pelican': {
		name: 'Dalmatian Pelican',
		shortDescription: 'The vulnerable Dalmatian pelican gliding over wetlands with its broad bill.'
	},
	'fauna_marine_seabird': {
		name: 'Seabird / Gull',
		shortDescription: 'A flock of silver gulls soaring over coastal cliffs and open sea.'
	},
	'fauna_heron_stork': {
		name: 'Grey Heron',
		shortDescription: 'An elegant, long-legged grey heron standing motionless in shallow reeds, watching for prey.'
	},
	'fauna_wild_duck': {
		name: 'Mallard',
		shortDescription: 'A pair of green-headed mallards leaving ripples on still shores.'
	},
	'fauna_kingfisher': {
		name: 'Common Kingfisher',
		shortDescription: 'A small kingfisher flashing bright turquoise wings over clear streams.'
	},
	'fauna_coastal_tern': {
		name: 'Little Tern (Sea Swallow)',
		shortDescription: 'A white tern with forked tail and black cap darting over the water.'
	},
	'fauna_soaring_raptor': {
		name: 'Soaring Raptor (Eagle)',
		shortDescription: 'An eagle circling on broad wings in thermals above canyons and mountain ridges.'
	},
	'fauna_riparian_frog': {
		name: 'Water Frog',
		shortDescription: 'A bright green Anatolian water frog basking on wet shoreline stones.'
	},
	'fauna_freshwater_turtle': {
		name: 'Freshwater Turtle',
		shortDescription: 'A calm freshwater turtle warming itself on a half-submerged mossy log.'
	},
	'atmo_spring_bloom_mist': {
		name: 'Spring Blossom Mist',
		shortDescription: 'Light blossom pollen and morning haze drifting over water on fresh spring mornings.'
	},
	'atmo_summer_haze': {
		name: 'Summer Sun Haze',
		shortDescription: 'Soft golden light and a veil of evaporation rising from the horizon on hot summer days.'
	},
	'atmo_autumn_flock_glow': {
		name: 'Autumn Migration Flock',
		shortDescription: 'A migrant flock receding in V formation through amber autumn light.'
	},
	'atmo_winter_snow_ice': {
		name: 'Winter Snow Ridge and Ice',
		shortDescription: 'A thin ice edge and silvery snow haze forming along shores in cold winter months.'
	},
	'atmo_clear_sunbeam': {
		name: 'Clear Sky Sunbeam',
		shortDescription: 'Natural shafts of daylight descending at a calm angle from clear skies onto the water.'
	},
	'atmo_breeze_ripples': {
		name: 'Gentle Breeze Traces',
		shortDescription: 'Calm wind streamlines indicating direction over open water and reed beds.'
	},
	'atmo_overcast_cloud': {
		name: 'Partly Cloudy Sky',
		shortDescription: 'Layered grey-blue clouds softening the light above the water.'
	},
	'atmo_mountain_mist': {
		name: 'Mountain Mist',
		shortDescription: 'A cool mist layer drifting slowly along valley floors and the feet of high mountain lakes.'
	},
	'fauna_water_buffalo': {
		name: 'Anatolian Water Buffalo',
		shortDescription: 'A native water buffalo with strong backward-curving horns roaming wetland meadows.'
	},
	'fauna_abant_trout': {
		name: 'Abant Trout',
		shortDescription: 'An endemic trout of cold mountain lakes, marked with amber-ringed spots.'
	},
	'fauna_black_sea_dolphin': {
		name: 'Common Bottlenose Dolphin',
		shortDescription: 'A marine mammal with a curved dorsal fin gliding through open sea and strait passages.'
	},
	'fauna_otter': {
		name: 'Eurasian Otter',
		shortDescription: 'A glossy-furred riparian mammal living along clean rivers, lakes and reservoir shores.'
	},
	'geo_thermal_vent': {
		name: 'Submerged Thermal Vent',
		shortDescription: 'A hot-water vent encrusted with minerals rising from volcanic and karstic lake beds.'
	},
	'geo_karst_sinkhole': {
		name: 'Karst Sinkhole / Doline',
		shortDescription: 'A characteristic karst depression holding deep turquoise water within layered limestone.'
	},
	'struct_bird_tower': {
		name: 'Birdwatching Tower',
		shortDescription: 'A timber stilted observation tower beside wetlands and lakeshores.'
	},
	'struct_hydro_station': {
		name: 'Hydrometry Station',
		shortDescription: 'A shoreline monitoring station with a water-level gauge and solar-powered measurement hut.'
	},
} as const satisfies EntityDictionary;

export class UnknownEntityIdError extends Error {
	readonly entityId: string;
	constructor(entityId: string) {
		super(`unknown Workshop entity id: ${entityId}`);
		this.name = 'UnknownEntityIdError';
		this.entityId = entityId;
	}
}

const ENTITY_DICTIONARIES: Record<Locale, EntityDictionary> = {
	tr: ENTITY_TR,
	en: ENTITY_EN
};

/** Strict lookup: unknown entity ids fail loud instead of returning raw keys. */
export function entityTranslation(id: CanonicalEntityId, locale: Locale): EntityTranslation {
	if (!Object.prototype.hasOwnProperty.call(ENTITY_TR, id)) {
		throw new UnknownEntityIdError(String(id));
	}
	return ENTITY_DICTIONARIES[locale][id];
}

export function entityName(id: CanonicalEntityId, locale: Locale): string {
	return entityTranslation(id, locale).name;
}

export function entityShortDescription(id: CanonicalEntityId, locale: Locale): string {
	return entityTranslation(id, locale).shortDescription;
}
