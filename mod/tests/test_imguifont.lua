-- luajit mod/tests/test_imguifont.lua  (imguifont.lua: the mod's windows in their language's font)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local language = 'ja-JP'
package.loaded['beamngEarth/i18n'] = { language = function() return language end }
local F = require('beamngEarth/imguifont')

T.check(F.fontOf('ja-JP') == 'notosans_jp_regular' and F.fontOf('ja') == 'notosans_jp_regular', 'Japanese')
T.check(F.fontOf('ko-KR') == 'notosans_kr_regular', 'Korean')
T.check(F.fontOf('zh-Hans') == 'notosans_sc_regular' and F.fontOf('zh_Hant') == 'notosans_tc_regular', 'Chinese, both')
T.check(F.fontOf('en') == nil and F.fontOf('pl-PL') == nil and F.fontOf(nil) == nil, "others: the game's own")

local names, stack, deepest = { [0] = 'opensans_regular', 'notosans_jp_regular' }, {}, nil
ui_imgui = {
  IoFontsGetCount = function() return 2 end, IoFontsGetName = function(i) return names[i] end,
  PushFont2 = function(i) stack[#stack + 1] = i end, PopFont = function() stack[#stack] = nil end,
}
local function draw(a) deepest = { #stack, stack[#stack], a } end
F.with(draw, 7)
T.check(deepest[1] == 1 and deepest[2] == 1 and deepest[3] == 7 and #stack == 0, 'drawn in the Japanese font, taken off after')
local ok, err = pcall(F.with, function() error('boom') end)
T.check(not ok and tostring(err):find('boom', 1, true) and #stack == 0, 'an error goes on, the font is off')
language = 'ko-KR'
F.with(draw, 8)
T.check(deepest[1] == 0 and deepest[3] == 8, 'a font the game does not have: drawn as before')
language = 'en'
F.with(draw, 9)
T.check(deepest[1] == 0 and deepest[3] == 9, 'English: as before')
ui_imgui = nil
F.with(draw, 10)
T.check(deepest[3] == 10, 'no ImGui')
T.done('test_imguifont')
