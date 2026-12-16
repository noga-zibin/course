import type {PublicPage} from '../core/links';

export type PublicPageProps = {
  page: PublicPage;
  onClose: () => void;
  onNavigate: (url: string) => void;
  onAccount: () => void;
};

// On web, public pages are standalone documents, including before login.
export function PublicPageDialog(_props: PublicPageProps) { return null; }
