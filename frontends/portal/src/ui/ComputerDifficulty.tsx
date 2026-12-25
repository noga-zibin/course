import React from 'react';
import type {ComputerDifficulty} from '../core/computer-difficulty';
import {copyText} from '../platform/i18n';
import {Button, Dialog, Row} from './components';

export function ComputerDifficultyChoices({onChoose, disabled}: {
  onChoose: (difficulty: ComputerDifficulty) => void;
  disabled?: boolean;
}) {
  return <Row>
    <Button secondary disabled={disabled} onPress={()=>onChoose('easy')}>{copyText('Easy')}</Button>
    <Button secondary disabled={disabled} onPress={()=>onChoose('medium')}>{copyText('Medium')}</Button>
    <Button secondary disabled={disabled} onPress={()=>onChoose('hard')}>{copyText('Hard')}</Button>
  </Row>;
}

export function ComputerDifficultyDialog({onChoose,onClose}: {
  onChoose: (difficulty: ComputerDifficulty) => void;
  onClose: () => void;
}) {
  return <Dialog visible compact instant title={copyText('Computer difficulty')} onClose={onClose}>
    <ComputerDifficultyChoices onChoose={onChoose}/>
  </Dialog>;
}
