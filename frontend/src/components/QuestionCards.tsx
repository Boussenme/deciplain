import React, { useId, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import type { OwnerQuestion, QuestionAnswers } from '../orchestratorTypes';
import { ARCHITECT } from '../roleNames';
import './BuildRunCard.css';
import './QuestionCards.css';

type Answer = QuestionAnswers['answers'][number];
const OWN = -1;

interface Props {
  questions: OwnerQuestion[];
  messageId: string;
  busy: boolean;
  onAnswer: (answers: QuestionAnswers, shown: string) => void;
}

/** The Architect's questions, one card at a time. The recommended choice is set already, so Enter is enough. */
export const QuestionCards: React.FC<Props> = ({ questions, messageId, busy, onAnswer }) => {
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState<number[]>(() => questions.map((q) => (q.choices.length ? 0 : OWN)));
  const [own, setOwn] = useState<string[]>(() => questions.map(() => ''));
  const ownField = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const id = useId();
  const q = questions[step];
  const last = step === questions.length - 1;

  const pick = (choice: number) => setPicked((all) => all.map((p, i) => (i === step ? choice : p)));
  const go = (to: number) => {
    setStep(to);
    window.requestAnimationFrame(() => heading.current?.focus());
  };
  const send = (upTo: number) => {
    const answers: Answer[] = questions.map((_, i) => {
      if (i >= upTo) return { choice: null, text: '' };
      return picked[i] === OWN ? { choice: null, text: own[i].trim() } : { choice: picked[i], text: '' };
    });
    const shown = questions.map((x, i) => `${x.text}\n→ ${answers[i].text || (answers[i].choice === null ? 'You choose.' : x.choices[answers[i].choice].label)}`);
    onAnswer({ message_id: messageId, answers }, ['My answers:', ...shown].join('\n\n'));
  };
  const needsWords = picked[step] === OWN && !own[step].trim();

  return (
    <form
      className="build-run question-cards"
      data-testid="question-cards"
      onSubmit={(e) => {
        e.preventDefault();
        if (busy || needsWords) return;
        if (last) send(questions.length);
        else go(step + 1);
      }}
    >
      <div className="question-head">
        <h3 id={`${id}-q`} ref={heading} tabIndex={-1} className="break-anywhere">{q.text}</h3>
        {questions.length > 1 && <span className="build-run-quiet">{step + 1} of {questions.length}</span>}
      </div>
      <div role="radiogroup" aria-labelledby={`${id}-q`} className="question-choices">
        {q.choices.map((c, i) => (
          <label key={`${step}-${i}`} className={`question-choice${picked[step] === i ? ' is-on' : ''}`}>
            <input type="radio" name={`${id}-${step}`} checked={picked[step] === i} onChange={() => pick(i)} />
            <span className="break-anywhere">
              <strong>{c.label}</strong>
              {i === 0 && q.choices.length > 1 && <em>Recommended</em>}
              {c.hint && <small>{c.hint}</small>}
            </span>
          </label>
        ))}
        <label key={`${step}-own`} className={`question-choice${picked[step] === OWN ? ' is-on' : ''}`}>
          <input
            type="radio"
            name={`${id}-${step}`}
            checked={picked[step] === OWN}
            aria-label="Something else"
            onChange={() => {
              pick(OWN);
              ownField.current?.focus();
            }}
          />
          <input
            ref={ownField}
            type="text"
            className="question-own"
            maxLength={2000}
            placeholder={q.choices.length ? 'Something else: write it here' : 'Write your answer here'}
            aria-label="Your own answer"
            value={own[step]}
            onFocus={() => pick(OWN)}
            onChange={(e) => {
              const words = e.target.value;
              setOwn((all) => all.map((t, i) => (i === step ? words : t)));
              pick(OWN);
            }}
            data-testid="question-own"
          />
        </label>
      </div>
      <div className="build-run-actions question-actions">
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => send(step)} data-testid="question-you-choose">
          {step === 0 ? 'Choose for me' : 'Choose the rest for me'}
        </button>
        <span className="question-steps">
          {step > 0 && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => go(step - 1)}>
              <ArrowLeft size={13} aria-hidden="true" /> Back
            </button>
          )}
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy || needsWords} data-testid="question-next">
            {last ? 'Start the work' : 'Next'} {!last && <ArrowRight size={13} aria-hidden="true" />}
          </button>
        </span>
      </div>
      <p className="build-run-quiet">After the last answer, the {ARCHITECT} starts by itself.</p>
    </form>
  );
};
