import {destinations} from './site';

// Native bundles are installed locally, so destinations are synchronous.
export function useDestinations(_needed:boolean):typeof destinations|null { return destinations; }
export function warmSiteAfterLogin() {}
export function EmbeddedPreview({element}:{element:HTMLElement}) {
  const Host=destinations.EmbeddedGameHost;
  return <Host spec={JSON.parse(element.textContent||'null')}/>;
}
