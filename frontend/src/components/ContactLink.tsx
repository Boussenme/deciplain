import React, { useState } from 'react';
import { Mail } from 'lucide-react';

/** The public address for questions and requests. Deciplain sends nothing: the person's own mail program opens. */
export const CONTACT_EMAIL = 'contact@boussen.me';

export const ContactLink: React.FC<{ children?: React.ReactNode }> = ({ children }) => {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(CONTACT_EMAIL);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false); // the address is on screen and can be selected
    }
  };
  return (
    <p className="contact-line">
      <Mail size={14} aria-hidden="true" />
      <span>
        {children}{' '}
        <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
      </span>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void copy()} aria-label={`Copy ${CONTACT_EMAIL}`}>
        {copied ? 'Copied' : 'Copy'}
      </button>
    </p>
  );
};
