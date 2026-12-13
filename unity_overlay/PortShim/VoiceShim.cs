// The APK ships only the voice languages chosen in the builder (--voice-language, first = default). Our own code.
// port-surgery `redirect` routes here:
//  - AkSoundEngine.SetCurrentLanguage: a language that was not shipped falls back to the default.
//  - the language page's IGeneralSettingsProvider.SetVOLocale / VOLocaleIndex: the menu lists only shipped voices
//    (OptionsShim filters the list), so its positions are mapped to and from the game's own voice index.
using System;
using System.Collections.Generic;
using System.Linq;
using Dlala.Tomes.Application.GameSettings;
using Dlala.Tomes.Localization;
using UnityEngine;
using UnityEngine.Localization;

namespace PortShim
{
    public static class VoiceShim
    {
        static int[] kept;      // game voice indices whose Wwise language folder ships, in menu order
        static string[] paths;  // their folders

        public static AKRESULT SetCurrentLanguage(string requested) =>
            AkSoundEngine.SetCurrentLanguage(Array.IndexOf(VoiceLanguage.Shipped, requested) >= 0 ? requested : VoiceLanguage.Shipped[0]);

        // Voice option i -> locale -> Wwise folder, from the game's own two lookup assets.
        public static int[] Kept(int count)
        {
            if (kept != null) return kept;
            var options = Resources.FindObjectsOfTypeAll<OptionIndexLocalizationData>().FirstOrDefault();
            var audio = Resources.FindObjectsOfTypeAll<AudioLocalizationData>().FirstOrDefault();
            var idx = new List<int>(); var dirs = new List<string>();
            for (int i = 0; i < count && options && audio; i++)
            {
                string dir = null;
                try { dir = audio.GetLocaleAudioLanguagePath(Locale.CreateLocale(options.GetLocaleForIndexVO(i))); } catch (Exception) { }
                if (Array.IndexOf(VoiceLanguage.Shipped, dir) >= 0) { idx.Add(i); dirs.Add(dir); }
            }
            if (idx.Count == 0)  // lookup failed: show the full list rather than an empty one
            {
                Debug.LogWarning("[PortVoice] voice lookup failed; showing every voice language");
                return Enumerable.Range(0, count).ToArray();
            }
            paths = dirs.ToArray();
            return kept = idx.ToArray();
        }

        public static void SetVOLocale(IGeneralSettingsProvider settings, int shown) =>
            settings.SetVOLocale(kept != null && shown >= 0 && shown < kept.Length ? kept[shown] : shown);

        public static int VOLocaleIndex(IGeneralSettingsProvider settings)
        {
            int index = settings.VOLocaleIndex;
            if (kept == null) return index;
            int shown = Array.IndexOf(kept, index);
            // a saved voice that was not shipped plays the default (SetCurrentLanguage), so show the default
            return shown >= 0 ? shown : Math.Max(0, Array.IndexOf(paths, VoiceLanguage.Shipped[0]));
        }
    }
}
