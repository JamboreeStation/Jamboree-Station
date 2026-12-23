// SPDX-License-Identifier: AGPL-3.0-only
// Port of Wolfgate PR #816 (ImogenOC), CableSystem.ReAnchor.cs.
// https://github.com/VanguardControl/Wolfgate/pull/816
// Original: dfafb02a4aaf153498848037cc407f2d44657d30

using Content.Server.Power.Components;
using Robust.Shared.Map.Components;

namespace Content.Server.Power.EntitySystems;

public sealed partial class CableSystem
{
    private readonly HashSet<EntityUid> _wgPendingCut = new();

    // Grid transfers temporarily unanchor cables while the old tile still exists.
    private bool WGDeferCut(EntityUid uid, TransformComponent xform)
    {
        if (!TryComp(xform.GridUid, out MapGridComponent? grid))
            return false;

        var indices = _map.TileIndicesFor(xform.GridUid.Value, grid, xform.Coordinates);
        if (!_map.TryGetTileRef(xform.GridUid.Value, grid, indices, out var tile) || tile.Tile.IsEmpty)
            return false;

        _wgPendingCut.Add(uid);
        return true;
    }

    public override void Update(float frameTime)
    {
        base.Update(frameTime);

        if (_wgPendingCut.Count == 0)
            return;

        foreach (var uid in _wgPendingCut)
        {
            if (TerminatingOrDeleted(uid) || EntityManager.IsQueuedForDeletion(uid) || !TryComp(uid, out CableComponent? cable))
                continue;

            var xform = Transform(uid);
            if (xform.Anchored)
                continue;

            Spawn(cable.CableDroppedOnCutPrototype, xform.Coordinates);
            QueueDel(uid);
        }

        _wgPendingCut.Clear();
    }
}
