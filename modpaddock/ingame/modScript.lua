local ok, err = pcall(function()
extensions.load("modpaddock_repo")
if setExtensionUnloadMode then
  setExtensionUnloadMode("modpaddock_repo", "manual")
end
d)
 not ok then
print("[ModPaddock] modScript: " .. tostring(err))
d