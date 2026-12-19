// Hand-authored demo poses, not a validated ISL dictionary. HEAD, PAIN and
// FEVER are approximate studies of the supplied videos. HELLO and YOU are
// illustrative gestures. Positions use shoulder-centred, camera-facing axes.
// Each target is [wrist, finger direction, palm normal, finger curl, thumb spread].
const rest = [[-.62,-1.48,.93], [.82,-.45,.34], [0,-.5,-1], .25, .55];
const raised = [[-1.06,.24,.84], [0,1,0], [0,0,1], .03, 1];
const point = [[-.58,-.12,1.51], [.22,.12,1], [.85,0,-.2], 1, .36];
const crown = [[-.665,1.31,.235], [.88,.49,0], [.49,-.88,0], .02, .25];
const ache = [[-.92,.11,1.06], [.31,.94,.04], [.9,-.25,.35], .55, 1];
const cheek = [[-.555,.361,.61], [.46,.89,0], [0,0,-1], 1, 1];
function offset([wrist, direction, normal, curl, thumb], dx, dy, dz, tilt=0, bend=curl) {
  return [[wrist[0]+dx, wrist[1]+dy, wrist[2]+dz],
    [direction[0]+tilt, direction[1], direction[2]], normal, bend, thumb];
}
export const motions = new Map([
  ['HELLO', [[0,rest],[.28,raised],[.41,offset(raised,-.12,0,0,-.38)],
    [.58,offset(raised,.1,0,0,.36)],[.72,raised],[1,rest]]],
  ['YOU', [[0,rest],[.32,point],[.52,offset(point,.08,.02,.29)],
    [.71,point],[1,rest]]],
  ['HEAD', [[0,rest],[.21,offset(raised,-.2,.26,-.34)],
    [.38,offset(crown,-.09,.08,0)],[.54,crown],[.69,crown],
    [.82,offset(raised,-.2,.26,-.34)],[1,rest]]],
  ['PAIN', [[0,rest],[.28,ache],[.43,offset(ache,-.07,.08,0,-.28,.36)],
    [.56,offset(ache,.04,0,0,.21,.66)],[.7,offset(ache,-.05,.04,0,-.19,.46)],[1,rest]]],
  ['FEVER', [[0,rest],[.28,cheek],[.43,offset(cheek,0,.04,0)],
    [.54,cheek],[.68,offset(cheek,0,.035,0)],[.76,cheek],[1,rest]]],
]);

// Select one complete source. A missing negation can reverse the meaning.
// Never splice a recorded sign into a different style of demonstration.
export function playbackMode(item, library, has3D) {
  if (item.unknown?.length || !item.sentences.length ||
      item.sentences.some(s => !s.glosses.length || (s.negated && !s.glosses.includes('NO')))) return 'text';
  const labels = item.sentences.flatMap(s => s.glosses);
  if (labels.every(g => library?.clips.has(g))) return 'recorded';
  if (has3D && labels.every(g => motions.has(g))) return 'demo';
  return 'text';
}

export function sample(gloss, time) {
  const keys = motions.get(gloss);
  if (!keys) return [rest, rest, 0];
  let i = 1;
  while (i < keys.length - 1 && keys[i][0] < time) i++;
  const [a, start] = keys[i-1], [b, end] = keys[i];
  const t = Math.max(0, Math.min(1, (time-a)/(b-a)));
  return [start, end, t*t*(3-2*t)];
}
