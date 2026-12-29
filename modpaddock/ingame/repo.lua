-- Talks to ModPaddock on this computer without blocking the game.
local M = {}
local socket
for _, name in ipairs({
  "libs/luasocket/socket.socket",
  "socket.socket",
  "socket",
}) do
  local ok, mod = pcall(require, name)
  if ok and mod then
    socket = mod
    break
  end
end

if not socket then
  print("[ModPaddock] luasocket not available")
  return {
    request = function(id)
      if guihooks and guihooks.trigger then
        guihooks.trigger("ModPaddockReply", { id = id, status = 0 })
      end
    end,
    onUpdate = function() end,
  }
end
local PORT = __PORT__
local pending = {}
local token

local function reply(job, status, text)
  local ok, data = pcall(jsonDecode, text or "")
  guihooks.trigger("ModPaddockReply", { id = job.id, status = status, data = ok and data or nil })
end

local function open(job, method, path, body)
  local connection = socket.tcp()
  connection:settimeout(0.3)
  if not connection:connect("127.0.0.1", PORT) then
    connection:close()
    return false
  end
  connection:settimeout(0)
  local lines = { method .. " " .. path .. " HTTP/1.1", "Host: 127.0.0.1", "Connection: close" }
  if method ~= "GET" then
    lines[#lines + 1] = "Content-Type: application/json"
    lines[#lines + 1] = "X-MP-Token: " .. (token or "")
    lines[#lines + 1] = "Content-Length: " .. #body
  end
  job.connection, job.sent, job.received = connection, 0, {}
  job.out = table.concat(lines, "\r\n") .. "\r\n\r\n" .. (body or "")
  job.deadline = socket.gettime() + 30
  pending[#pending + 1] = job
  return true
end

local function finish(job, response)
  local status = tonumber(response:match("^HTTP/1%.%d (%d+)")) or 0
  local body = response:match("\r\n\r\n(.*)$") or ""
  if job.next then
    -- That was the page holding the session token: now send the real request.
    token = body:match('MP_TOKEN = "([^"]+)"')
    local wanted = job.next
    if not token or not open({ id = job.id }, wanted[1], wanted[2], wanted[3]) then
      reply(job, 0)
    end
    return
  end
  reply(job, status, body)
end

local function request(id, method, path, body)
  local job = { id = id }
  local sent
  if method ~= "GET" and not token then
    job.next = { method, path, body }
    sent = open(job, "GET", "/")
  else
    sent = open(job, method, path, body)
  end
  if not sent then reply(job, 0) end
end

local function onUpdate()
  for i = #pending, 1, -1 do
    local job = pending[i]
    local done, response = false, nil
    if job.sent < #job.out then
      local last, problem, partial = job.connection:send(job.out, job.sent + 1)
      job.sent = last or partial or job.sent
      done = not last and problem ~= "timeout"
    else
      local all, problem, partial = job.connection:receive(65536)
      local chunk = all or partial
      if chunk and #chunk > 0 then job.received[#job.received + 1] = chunk end
      if problem == "closed" then
        done, response = true, table.concat(job.received)
      end
    end
    if done or socket.gettime() > job.deadline then
      job.connection:close()
      table.remove(pending, i)
      if response then finish(job, response) else reply(job, 0) end
    end
  end
end

-- Make the running game match ModPaddock, or it would write its old state back.
local function sync(text)
  local ok, list = pcall(jsonDecode, text)
  if not ok or type(list) ~= "table" or not core_modmanager then return end
  local wanted = {}
  for _, item in ipairs(list) do wanted[item.path:lower()] = item.enabled end
  for name, mod in pairs(core_modmanager.getMods() or {}) do
    local want = mod.fullpath and wanted[mod.fullpath:lower()]
    if want ~= nil and want ~= (mod.active ~= false) then
      if want then core_modmanager.activateMod(name) else core_modmanager.deactivateMod(name) end
    end
  end
end

M.sync = sync
M.request = request
M.onUpdate = onUpdate
return M
