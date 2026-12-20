-- The font our ImGui windows are drawn in. The game loads a Noto Sans for Japanese and Korean, but its table of fonts by
-- language (settings/imguiFonts.json) names only the Chinese ones: every other language gets Open Sans, where each
-- Japanese or Korean letter is a replacement mark. So our own drawing runs with the mod's language's font pushed
-- (the game's windows are left as they are). Engine-only but for M.fontOf.
local i18n = require('beamngEarth/i18n')
local M = {}

local FONTS = { ja = 'notosans_jp_regular', ko = 'notosans_kr_regular', ['zh-hans'] = 'notosans_sc_regular',
  ['zh-hant'] = 'notosans_tc_regular' }

-- The font of a catalog's language tag, nil: the game's own.
function M.fontOf(tag)
  if type(tag) ~= 'string' then return nil end
  tag = tag:lower():gsub('_', '-')
  return FONTS[tag] or FONTS[tag:match('^[a-z]+') or '']
end

local known = {}        -- font name -> its index in the game's list, false: not there
local function indexOf(im, name)
  if known[name] == nil then
    local ok, at = pcall(function()
      for i = 0, im.IoFontsGetCount() - 1 do
        local n = im.IoFontsGetName(i)
        if (type(n) == 'string' and n or ffi.string(n)) == name then return i end
      end
      return false
    end)
    known[name] = ok and at or false
  end
  return known[name]
end

-- fn(a) with the language's font; an error in fn goes on to the caller after the font is taken off again.
function M.with(fn, a)
  local im = rawget(_G, 'ui_imgui')
  local name = im and M.fontOf(i18n.language())
  local index = name and indexOf(im, name)
  if not index then return fn(a) end
  im.PushFont2(index)
  local ok, err = pcall(fn, a)
  im.PopFont()
  if not ok then error(err, 0) end
end

return M
