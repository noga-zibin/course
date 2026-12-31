import React from 'react';
import {Circle, Line, Polygon} from 'react-native-svg';
import G from './SceneGroup';
import {pieceSize, targetBox} from './interactions';
import {position} from './validation';
import type {GameSpec, Scene, UIEvent} from './types';

// Draw in the same coordinate system as the resolved board. Outlines stay
// legible on both light and dark art, without intercepting board gestures.
export function PracticeGuide({spec, scene, gesture, unit}: {
  spec: GameSpec; scene: Scene; gesture: UIEvent; unit: number;
}) {
  function marker(id: string) {
    const piece = scene.pieces?.find(p => p.id === id && !p.hidden);
    if (piece) {
      const {x, y} = position(spec, piece);
      const {width, height} = pieceSize(spec, piece);
      return {x, y, size: Math.min(width, height) * (piece.scale ?? 1)};
    }
    const target = scene.targets?.find(t => t.id === id);
    if (!target) return;
    const box = targetBox(spec, target);
    return {x: box.x + box.width / 2, y: box.y + box.height / 2, size: Math.min(box.width, box.height)};
  }
  const start = marker(gesture.id);
  const end = gesture.target_id ? marker(gesture.target_id) : undefined;
  if (!start || (gesture.type === 'drop' && !end)) return null;
  const radius = (size: number) => Math.max(9 * unit, Math.min(size * .56, 30 * unit));
  const ink = '#101b2e';
  const ring = (point: typeof start, color: string) => <G>
    <Circle cx={point.x} cy={point.y} r={radius(point.size)} fill="none" stroke={ink} strokeWidth={5 * unit}/>
    <Circle cx={point.x} cy={point.y} r={radius(point.size)} fill="none" stroke={color} strokeWidth={3 * unit}/>
  </G>;
  const length = end ? Math.hypot(end.x - start.x, end.y - start.y) - radius(end.size) : 0;
  return <G pointerEvents="none" testID="tutorial-guide">
    {end && length > radius(start.size) + 7 * unit &&
      <G transform={`translate(${start.x} ${start.y}) rotate(${Math.atan2(end.y - start.y, end.x - start.x) * 180 / Math.PI})`}>
        <Line x1={radius(start.size)} y1={0} x2={length - 4 * unit} y2={0} stroke={ink} strokeWidth={4 * unit}/>
        <Line x1={radius(start.size)} y1={0} x2={length - 4 * unit} y2={0} stroke="#fff" strokeWidth={2 * unit}/>
        <Polygon points={`${length},0 ${length - 7 * unit},${-5 * unit} ${length - 7 * unit},${5 * unit}`}
          stroke={ink} strokeWidth={unit} fill="#fff"/>
      </G>}
    {ring(start, '#42dfff')}
    {end && ring(end, '#ffcf35')}
  </G>;
}
