-- Japan's white guard rails (server guardrails.japan_rows: a tile in Japan names its Italy rail groups guardrail_jp*):
-- the stock Italy rail pieces with their steel material swapped for the white paint of Japan's rails
-- (bne_jp_guardrail_white, jp_signs/main.materials.json). Derived from the player's own DAE into the user folder, as
-- signalshape.lua's left signal; no game asset is bundled. Until made (or where the stock shape is missing) the
-- groups keep the stock pieces.
local M = {}
M.MATERIAL = 'bne_jp_guardrail_white'
M.DIR = '/temp/beamngEarth/shapes/'
M.VERSION = 'v1'
-- group -> the stock piece (trees.lua's Italy rail groups, the same pieces)
M.STOCK = {
  guardrail_jp = 'italy_guardrails_basic', guardrail_jp_start = 'italy_guardrails_basic_end_cw',
  guardrail_jp_end = 'italy_guardrails_basic_end_ccw', guardrail_jp_back = 'italy_guardrails_basic',
  guardrail_jp_back_start = 'italy_guardrails_basic_end_ccw', guardrail_jp_back_end = 'italy_guardrails_basic_end_cw',
}

-- Pure: the DAE text with the rail's material (italy_guardrails: its name, symbol and id, not the italy_guardrails_*
-- node and mesh names) renamed to MATERIAL; nil when it has none.
function M.whiteDae(dae)
  if type(dae) ~= 'string' or not dae:find('<COLLADA', 1, true) then return nil end
  local out, n = dae:gsub('italy_guardrails([^_%w])', M.MATERIAL .. '%1')
  if n == 0 then return nil end
  return out
end

-- The derived shape's path (no extension) for a stock piece, made on first use; nil when it cannot be.
function M.ensure(stock)
  if not stock or not FS or not readFile or not writeFile then return nil end
  local path = M.DIR .. 'jp_white_' .. stock .. '_' .. M.VERSION
  if not FS:fileExists(path .. '.dae') then
    local text = M.whiteDae(readFile('/art/shapes/objects/' .. stock .. '.dae'))
    if not text then return nil end
    writeFile(path .. '.dae', text)
  end
  return FS:fileExists(path .. '.dae') and path or nil
end

return M
