import type { ComponentType } from 'react'
import { ChatPanel } from './chat/ChatPanel.tsx'
import { PicturePanel } from './media/PicturePanel.tsx'
import { RecordingPanel } from './media/RecordingPanel.tsx'
import { SpeechForm } from './media/SpeechForm.view.tsx'
import {
  EDITS,
  GENERATION,
  SPEECH,
  TRANSCRIPTION,
  TRANSLATION,
  VARIATIONS,
} from './media/tools.tsx'
import { ModelsPanel } from './models/ModelsPanel.tsx'
import type { PanelProps } from './playground.types.ts'
import { QuestionsPanel } from './questions/QuestionsPanel.tsx'
import { Trial } from './run/Trial.tsx'
import { TextPanel } from './texts/TextPanel.tsx'
import {
  COMPACTION,
  COMPLETIONS,
  EMBEDDINGS,
  MESSAGES_COUNT,
  MODERATION,
  RESPONSES_COUNT,
} from './texts/tools.tsx'
import { VoicePanel } from './voice/VoicePanel.tsx'

/** What tries each endpoint, by its place in the address. */
export const PANELS: Record<string, ComponentType<PanelProps>> = {
  chat: (props) => <ChatPanel {...props} api="chat" />,
  responses: (props) => <ChatPanel {...props} api="responses" />,
  completions: (props) => <TextPanel {...props} of={COMPLETIONS} />,
  embeddings: (props) => <TextPanel {...props} of={EMBEDDINGS} />,
  moderation: (props) => <TextPanel {...props} of={MODERATION} />,
  decisions: (props) => <QuestionsPanel {...props} api="decisions" />,
  compaction: (props) => <TextPanel {...props} of={COMPACTION} />,
  'token-count': (props) => <TextPanel {...props} of={RESPONSES_COUNT} />,
  models: ModelsPanel,
  'image-generation': (props) => <PicturePanel {...props} of={GENERATION} />,
  'image-edits': (props) => <PicturePanel {...props} of={EDITS} />,
  'image-variations': (props) => <PicturePanel {...props} of={VARIATIONS} />,
  speech: (props) => <Trial {...props} of={SPEECH} form={(state) => <SpeechForm {...state} />} />,
  transcription: (props) => <RecordingPanel {...props} of={TRANSCRIPTION} />,
  translation: (props) => <RecordingPanel {...props} of={TRANSLATION} />,
  realtime: VoicePanel,
  messages: (props) => <ChatPanel {...props} api="messages" />,
  'messages-token-count': (props) => <TextPanel {...props} of={MESSAGES_COUNT} />,
  'anthropic-models': ModelsPanel,
  'system-one': (props) => <QuestionsPanel {...props} api="systemone" />,
  'typesafe-models': ModelsPanel,
}
