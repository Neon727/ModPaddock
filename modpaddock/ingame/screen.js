;/* Added by ModPaddock: Repository + Installed screens. */
;(function () {
  if (window.__mpScreenRegistered) return
  window.__mpScreenRegistered = true
  var MP_BASE = "http://127.0.0.1:" + __MPPORT__

  angular.module('beamng.stuff')

  .controller('ModPaddockRepoController', ['$scope', '$rootScope', '$timeout', function ($scope, $rootScope, $timeout) {
    var mp = this
    var waiting = {}
    var sequence = 0
    mp.state = 'loading'
    mp.query = ''
    mp.sort = 'newest'
    mp.page = 1
    mp.mods = []
    mp.installed = {}
    mp.status = {}
    mp.total = 0
    $rootScope.mpRepoFailed = false
    $rootScope.mpRepoActive = true
    $scope.$on('$destroy', function () { $rootScope.mpRepoActive = false })
    if (!$rootScope.mpFilters) $rootScope.mpFilters = { category: '', author: '', hideAutomation: true }
    if (!$rootScope.mpCategories) $rootScope.mpCategories = []

    function fail() { mp.state = 'failed'; $rootScope.mpRepoFailed = true }

    function call(method, path, body, done) {
      var id = 'r' + (++sequence)
      var lua = bngApi.serializeToLua
      var timer = $timeout(function () { delete waiting[id]; done(0) }, 40000)
      waiting[id] = function (status, data) { $timeout.cancel(timer); done(status, data) }
      bngApi.engineLua('extensions.load("modpaddock_repo"); modpaddock_repo.request(' + lua(id) + ',' + lua(method) + ',' +
        lua(path) + ',' + lua(body ? JSON.stringify(body) : '') + ')')
    }

    $scope.$on('ModPaddockReply', function (event, reply) {
      var handler = waiting[reply.id]
      delete waiting[reply.id]
      if (handler) $scope.$evalAsync(function () { handler(reply.status, reply.data) })
    })

    mp.load = function (page) {
      mp.page = page || 1
      mp.message = 'Loading...'
      var f = $rootScope.mpFilters
      var path = '/api/browse?limit=24&page=' + mp.page +
        '&sort=' + encodeURIComponent(mp.sort) +
        '&query=' + encodeURIComponent(mp.query) +
        '&category=' + encodeURIComponent(f.category || '') +
        '&author=' + encodeURIComponent(f.author || '') +
        '&hide_automation=' + (f.hideAutomation ? 'true' : 'false')
      call('GET', path, null, function (status, data) {
        if (status !== 200 || !data || !data.items) {
          if (mp.state === 'loading') return fail()
          mp.message = 'Could not reach ModPaddock or the mod repository.'
          return
        }
        mp.mods = data.items
        mp.total = data.total || 0
        $rootScope.mpBrowseTotal = mp.total
        mp.message = data.items.length ? '' : 'No mods found.'
      })
    }

    function watch(mod, job) {
      call('GET', '/api/jobs/' + job, null, function (status, data) {
        if (status !== 200 || !data) mp.status[mod.id] = 'Unknown: check ModPaddock'
        else if (data.status === 'done') { mp.status[mod.id] = 'Installed'; mp.installed[mod.id] = true }
        else if (data.status === 'error') mp.status[mod.id] = 'Failed: ' + data.error
        else {
          mp.status[mod.id] = data.message
          $timeout(function () { watch(mod, job) }, 1000)
        }
      })
    }

    mp.install = function (mod) {
      mp.status[mod.id] = 'Starting...'
      call('POST', '/api/install', { mod_id: mod.id }, function (status, data) {
        if (status === 200 && data) watch(mod, data.job_id)
        else mp.status[mod.id] = 'Could not start the install'
      })
    }

    $rootScope.mpRepoReload = function () { mp.load(1) }

    call('GET', '/api/categories', null, function (status, data) {
      if (status === 200 && data && data.categories) $rootScope.mpCategories = data.categories
    })

    call('GET', '/api/installed', null, function (status, data) {
      if (status !== 200 || !data) return fail()
      ;(data.items || []).forEach(function (m) { if (m.repo_id) mp.installed[m.repo_id] = true })
      mp.load(1)
      mp.state = 'ready'
    })
    $timeout(function () { if (mp.state === 'loading') fail() }, 8000)
  }])

  .controller('ModPaddockFilterController', ['$scope', '$rootScope', function ($scope, $rootScope) {
    var mf = this
    mf.categories = []
    mf.total = 0
    mf.openCat = false
    if (!$rootScope.mpFilters) $rootScope.mpFilters = { category: '', author: '', hideAutomation: true }
    $rootScope.$watch('mpCategories', function (c) { mf.categories = c || [] })
    $rootScope.$watch('mpBrowseTotal', function (v) { mf.total = v || 0 })
    mf.apply = function () { if (typeof $rootScope.mpRepoReload === 'function') $rootScope.mpRepoReload() }
    mf.reset = function () {
      $rootScope.mpFilters.category = ''
      $rootScope.mpFilters.author = ''
      $rootScope.mpFilters.hideAutomation = true
      mf.apply()
    }
    mf.pick = function (v) { $rootScope.mpFilters.category = v; mf.openCat = false; mf.apply() }
  }])

  .controller('ModPaddockLocalController', ['$scope', '$rootScope', '$timeout', function ($scope, $rootScope, $timeout) {
    var ml = this
    var waiting = {}
    var sequence = 0
    ml.state = 'loading'
    ml.mods = []
    ml.search = ''
    ml.filter = 'all'
    ml.status = {}
    ml.error = ''
    $rootScope.mpLocalFailed = false

    function fail() { ml.state = 'failed'; $rootScope.mpLocalFailed = true }

    function call(method, path, body, done) {
      var id = 'l' + (++sequence)
      var lua = bngApi.serializeToLua
      var timer = $timeout(function () { delete waiting[id]; done(0) }, 40000)
      waiting[id] = function (status, data) { $timeout.cancel(timer); done(status, data) }
      bngApi.engineLua('extensions.load("modpaddock_repo"); modpaddock_repo.request(' + lua(id) + ',' + lua(method) + ',' +
        lua(path) + ',' + lua(body ? JSON.stringify(body) : '') + ')')
    }

    $scope.$on('ModPaddockReply', function (event, reply) {
      var handler = waiting[reply.id]
      delete waiting[reply.id]
      if (handler) $scope.$evalAsync(function () { handler(reply.status, reply.data) })
    })

    ml.imgUrl = function (m) {
      var u = m.image_url || ''
      if (!u) return ''
      if (u.charAt(0) === '/') return MP_BASE + u
      return u
    }

    ml.refresh = function () {
      call('GET', '/api/installed', null, function (status, data) {
        if (status !== 200 || !data) {
          if (ml.state === 'loading') return fail()
          ml.error = 'Could not reach ModPaddock. Make sure it is running.'
          return
        }
        ml.mods = data.items || []
        ml.state = 'ready'
        ml.error = ''
      })
    }

    ml.action = function (mod, verb) {
      if (!mod || ml.status[mod.filename]) return
      var paths = { enable: '/api/enable', disable: '/api/disable', del: '/api/delete' }
      var labels = { enable: 'Enabling...', disable: 'Disabling...', del: 'Deleting...' }
      ml.status[mod.filename] = labels[verb]
      call('POST', paths[verb], { filename: mod.filename }, function (status, data) {
        if (status === 200 && data && data.ok) {
          delete ml.status[mod.filename]
          ml.refresh()
        } else {
          ml.status[mod.filename] = 'Failed (' + (status || 'no reply') + ')'
          $timeout(function () { delete ml.status[mod.filename] }, 4000)
        }
      })
    }

    ml.visible = function () {
      var q = (ml.search || '').toLowerCase().trim()
      return ml.mods.filter(function (m) {
        if (ml.filter === 'enabled' && !m.enabled) return false
        if (ml.filter === 'disabled' && m.enabled) return false
        if (!q) return true
        var hay = ((m.title || '') + ' ' + (m.author || '') + ' ' + (m.filename || '')).toLowerCase()
        return hay.indexOf(q) !== -1
      })
    }

    ml.counts = function () {
      var en = 0
      ml.mods.forEach(function (m) { if (m.enabled) en++ })
      return { all: ml.mods.length, enabled: en, disabled: ml.mods.length - en }
    }

    ml.refresh()
    $timeout(function () { if (ml.state === 'loading') fail() }, 8000)
  }])
})()