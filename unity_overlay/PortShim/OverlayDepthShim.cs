// The game's 2D renderer draws the scene into its own color+depth texture and blits only color to the screen.
// Screen-space overlay UI then draws on the screen, depth-testing against the SCREEN's depth buffer, which the game
// never writes. Desktop GPUs hand over a clean one; tile GPUs (Mali) leave it undefined, so any overlay material with
// a depth test (e.g. TMP fonts shared with world-space text: unity_GUIZTestMode=4) is randomly discarded.
// Clearing the screen depth after the pipeline, before overlay UI, gives the same state a desktop GPU gives.
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace PortShim
{
    static class OverlayDepthShim
    {
        static CommandBuffer clear;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        static void Init()
        {
            clear = new CommandBuffer { name = "Port overlay depth clear" };
            clear.SetRenderTarget(BuiltinRenderTextureType.CameraTarget);
            clear.ClearRenderTarget(true, false, Color.clear);
            RenderPipelineManager.endContextRendering += Clear;
        }

        // shortcut: assumes the camera renders to an intermediate texture (true with this game's post-processing);
        // a camera drawing straight to the screen would lose its depth for overlay UI. Check before reusing elsewhere.
        static void Clear(ScriptableRenderContext context, List<Camera> cameras)
        {
            context.ExecuteCommandBuffer(clear);
            context.Submit();
        }
    }
}
