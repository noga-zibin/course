const CAROUSEL_LOOKAHEAD = 160;

// A page starts at a card boundary, but the browser stores a pixel offset.
// Keep the same leading card where possible, including on a shorter last page.
export function resizedCarouselOffset(offset: number, oldStep: number, newStep: number, limit: number) {
  const first = Math.round(offset / oldStep);
  return Math.max(0, Math.min(first * newStep, limit));
}

export class CatalogViewport {
  constructor(private scrollElement: () => Element | null) {}

  private top = 0;
  private height = 0;
  private listeners = new Set<() => void>();
  private observer?: IntersectionObserver;
  private webRows = new Map<Element, (visible: boolean) => void>();

  update(top: number, height: number) {
    if (top === this.top && height === this.height) return;
    this.top = top;
    this.height = height;
    for (const listener of this.listeners) listener();
  }

  resize(height: number) {
    this.update(this.top, height);
  }

  intersectsCover(y: number, screenHeight: number, prefetch = false) {
    const margin = prefetch ? CAROUSEL_LOOKAHEAD : 0;
    return y + 132 > this.top - margin && y < this.top + (this.height || screenHeight) + margin;
  }

  includes(y: number, height: number) {
    return this.height > 0 && y + height > this.top - CAROUSEL_LOOKAHEAD &&
      y < this.top + this.height + CAROUSEL_LOOKAHEAD;
  }

  subscribe(listener: () => void) {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  }

  observeElement(element: Element, listener: (visible: boolean) => void) {
    this.observer ??= new IntersectionObserver(entries => {
      for (const entry of entries) this.webRows.get(entry.target)?.(entry.isIntersecting);
    }, {root: this.scrollElement(), rootMargin: `${CAROUSEL_LOOKAHEAD}px 0px`});
    const observer = this.observer;
    this.webRows.set(element, listener);
    observer.observe(element);
    return () => {
      observer.unobserve(element);
      this.webRows.delete(element);
    };
  }
}
