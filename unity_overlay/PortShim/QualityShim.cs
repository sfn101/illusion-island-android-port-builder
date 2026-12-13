// The game picks UHD atlases on screens >= 1400 px tall (first launch) or from its "Full Resolution" option, but the
// Android build ships FHD atlases only. port-surgery's `redirect` routes the game's ProjectSettings.AtlasQuality
// writes here so UHD becomes FHD. Our own code; no game code here.
namespace PortShim
{
    public static class QualityShim
    {
        public static void SetAtlasQuality(ProjectSettings settings, AtlasQuality quality) =>
            settings.AtlasQuality = quality == AtlasQuality.UHD ? AtlasQuality.FHD : quality;
    }
}
