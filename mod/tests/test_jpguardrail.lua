-- Japan's white guard rails: the stock Italy rail's material renamed, its node and mesh names kept.
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
local J = require('beamngEarth/jpguardrail')
local dae = [[<COLLADA><library_materials><material id="italy_guardrails-material" name="italy_guardrails"/>
<material id="italy_curb_concrete-material" name="italy_curb_concrete"/></library_materials>
<library_geometries><geometry id="italy_guardrails_basic-mesh"><mesh><triangles material="italy_guardrails" count="1"/>
</mesh></geometry></library_geometries><library_visual_scenes><visual_scene><node name="italy_guardrails_basic_a0">
<instance_material symbol="italy_guardrails" target="#italy_guardrails-material"/></node></visual_scene>
</library_visual_scenes></COLLADA>]]
local out = J.whiteDae(dae)
T.check(out ~= nil, 'the stock rail derives')
out = out or ''
T.check(not out:find('"italy_guardrails"', 1, true) and not out:find('#italy_guardrails-material', 1, true),
  'its material, symbol and id renamed')
T.check(out:find('name="bne_jp_guardrail_white"', 1, true) and out:find('target="#bne_jp_guardrail_white-material"', 1, true),
  'to the white material')
T.check(out:find('italy_guardrails_basic-mesh', 1, true) and out:find('italy_guardrails_basic_a0', 1, true),
  'mesh and node names kept')
T.check(out:find('italy_curb_concrete', 1, true), 'other materials kept')
T.check(J.whiteDae('<COLLADA></COLLADA>') == nil and J.whiteDae(nil) == nil, 'nothing to rename: nil')
for g, stock in pairs(J.STOCK) do
  T.check(g:sub(1, 9) == 'guardrail' and stock:match('^italy_guardrails_basic'), g .. ': a barrier group on a stock piece')
end
T.done('test_jpguardrail')
