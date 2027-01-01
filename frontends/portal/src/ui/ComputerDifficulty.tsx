import React from 'react';
import type {ComputerDifficulty} from '../core/computer-difficulty';
import {copyText} from '../platform/i18n';
import {Button, Dialog, Notice, Row} from './components';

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

export function ComputerDifficultyDialog({onChoose,onClose,opening,error}: {
  onChoose: (difficulty: ComputerDifficulty) => void;
  onClose: () => void;
  opening?: ComputerDifficulty;
  error?: string;
}) {
  return <Dialog visible compact instant title={copyText('Computer difficulty')} onClose={opening ? undefined : onClose}>
    {error && <Notice error>{error}</Notice>}
    {opening ? <Notice busy role="status">
      {opening==='easy' ? copyText('Easy') : opening==='medium' ? copyText('Medium') : copyText('Hard')}
      {' · '}{copyText('Opening match…')}
    </Notice> : <ComputerDifficultyChoices onChoose={onChoose}/>}
  </Dialog>;
}
