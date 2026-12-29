function auditRosters(game, onlineTaps, allRosters) {
  const counts = onlineTaps ? game.allowed_player_counts.filter(count => count >= 2) : game.allowed_player_counts;
  if (onlineTaps && (!counts.length || (game.supported_match_kinds && !game.supported_match_kinds.includes('multiplayer')))) {
    throw new Error('No multiplayer roster for ' + game.id);
  }
  return allRosters ? counts : [Math.min(...counts)];
}

function tapButtonName(label) {
  const escaped = label.trim().replace(/\s+/g, ' ').replace(/[.*+?^$()|[\]{}\\]/g, '\\$&');
  // Portal puts Select first on tappable pieces. Other actions and longer
  // piece names sharing this prefix must not shift the planned index.
  return new RegExp('^' + escaped + ' ?: Select(?:, (?:Move|Rotate|Flip|Resize))*$');
}

module.exports = {auditRosters, tapButtonName};
