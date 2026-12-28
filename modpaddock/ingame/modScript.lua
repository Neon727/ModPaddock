local ok, err = pcall(function()
extensions.load("modpaddock_repo")
if setExtensionUnloadMode then
  setExtensionUnloadMode("modpaddock_repo", "manual")
end
end)
if not ok then
print("[ModPaddock] modScript: " .. tostring(err))
end
