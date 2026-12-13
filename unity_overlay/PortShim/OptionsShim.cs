// Options pages, our own code; port-surgery `redirect` routes UIOptionsList.Activate / OnFontLocaleChanged here.
// - Graphics: Android ships FHD atlases only, so the texture quality entry (index 2) is hidden everywhere. The game
//   already hides it the same way when the page opens in-game; this adds the main-menu path.
// - Language: the voice row (index 0) lists only the voice languages the builder shipped (see VoiceShim).
using System.Linq;
using Dlala.Tomes.PauseUI;

namespace PortShim
{
    public static class OptionsShim
    {
        public static void Activate(UIOptionsList list, UIOptionsList.ListItemData[] data)
        {
            list.Activate(ShippedVoices(list, data));
            if (list.GetComponentInParent<OptionsGraphicsPausePageUI>(true) != null)
                list.DisableOptionAtIndex(2);
        }

        public static void OnFontLocaleChanged(UIOptionsList list, UIOptionsList.ListItemData[] data) =>
            list.OnFontLocaleChanged(ShippedVoices(list, data));

        // A filtered copy: the page keeps its own full data and hands it to us again on every call.
        static UIOptionsList.ListItemData[] ShippedVoices(UIOptionsList list, UIOptionsList.ListItemData[] data)
        {
            if (list.GetComponentInParent<OptionsLanguagePausePageUI>(true) == null || data.Length == 0 || data[0].LanguageText == null)
                return data;
            var copy = (UIOptionsList.ListItemData[])data.Clone();
            var names = data[0].LanguageText;
            copy[0].LanguageText = VoiceShim.Kept(names.Length).Where(i => i < names.Length).Select(i => names[i]).ToArray();
            return copy;
        }
    }
}
