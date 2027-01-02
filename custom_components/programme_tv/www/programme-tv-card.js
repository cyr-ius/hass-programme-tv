/**
 * Programme TV card: TV guide with one row per channel and a time axis.
 *
 * The guide content comes from the broadcasters: it is only ever written with
 * textContent, never as HTML.
 */

const DOMAIN = "programme_tv";
const CARD_TYPE = "programme-tv-card";
const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const SLOT = 30 * MINUTE;
const REFRESH_INTERVAL = 5 * MINUTE;
const RETRY_DELAY = 10 * 1000;
const CLOCK_INTERVAL = 30 * 1000;
const PX_PER_MINUTE = 4;
const MAX_PERIOD = 48 * HOUR;
const DEFAULT_MAX_HEIGHT = 600;

const LABELS = {
  fr: {
    title: "Programme TV",
    now: "Maintenant",
    tonight: "Ce soir",
    earlier: "Plus tôt",
    later: "Plus tard",
    close: "Fermer",
    loading: "Chargement de la grille…",
    empty: "Aucun programme disponible",
    error: "Impossible de charger la grille",
    channels: "Chaînes (toutes si vide)",
    heading: "Titre",
    height: "Hauteur maximale (px)",
    season: "Saison",
    episode: "Épisode",
    remind: "Me le rappeler",
    unremind: "Annuler le rappel",
    follow: "Suivre l'émission",
    unfollow: "Ne plus suivre",
    reminded: "Rappel programmé",
    record: "Enregistrer",
    unrecord: "Annuler l'enregistrement",
    recorded: "Enregistrement programmé",
    failed: "Échec",
  },
  en: {
    title: "TV guide",
    now: "Now",
    tonight: "Tonight",
    earlier: "Earlier",
    later: "Later",
    close: "Close",
    loading: "Loading the guide…",
    empty: "No program available",
    error: "Unable to load the guide",
    channels: "Channels (all if empty)",
    heading: "Title",
    height: "Maximum height (px)",
    season: "Season",
    episode: "Episode",
    remind: "Remind me",
    unremind: "Cancel the reminder",
    follow: "Follow the show",
    unfollow: "Stop following",
    reminded: "Reminder set",
    record: "Record",
    unrecord: "Cancel the recording",
    recorded: "Recording scheduled",
    failed: "Failed",
  },
};

const labelsFor = (language) =>
  (language || "en").startsWith("fr") ? LABELS.fr : LABELS.en;

/** Same rule as the integration to recognize a show. */
const showKey = (title) => title.trim().replace(/\s+/g, " ").toLowerCase();

/** Accent colour of a program, from the French category name of the Freebox. */
const CATEGORY_COLORS = [
  [/film|cinéma|téléfilm/i, "#8e5bd0"],
  [/série|feuilleton/i, "#2f7fd6"],
  [/sport/i, "#2e9e5b"],
  [/info|journal|météo|magazine/i, "#d9822b"],
  [/jeunesse|anim/i, "#d64f8c"],
  [/documentaire|découverte/i, "#1f9a9a"],
  [/divertissement|jeu|spectacle|musi/i, "#c9a227"],
];

const categoryColor = (category) =>
  CATEGORY_COLORS.find(([pattern]) => pattern.test(category || ""))?.[1] ??
  "var(--secondary-text-color)";

/** Create an element; children are nodes or plain text. */
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child != null));
  return node;
};

const STYLE = `
  :host { display: block; }
  ha-card { overflow: hidden; }
  header { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 12px 16px; }
  h2 { flex: 1; margin: 0; font-size: 20px; font-weight: 500; white-space: nowrap; }
  button { font: inherit; color: inherit; cursor: pointer; }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .nav button { min-height: 36px; padding: 0 12px; border: 1px solid var(--divider-color);
    border-radius: 18px; background: none; }
  .nav button:hover { background: var(--secondary-background-color); }
  .nav { display: flex; gap: 6px; }
  .message { padding: 24px 16px; color: var(--secondary-text-color); text-align: center; }
  .message:empty { display: none; }
  .guide { position: relative; overflow: auto; border-top: 1px solid var(--divider-color); }
  .guide[hidden] { display: none; }
  /* Panel view: the guide takes the height left by the header. Its own height
     must not count (flex-basis 0), or the view would grow with the channels. */
  :host([panel]), :host([panel]) ha-card { height: 100%; }
  :host([panel]) ha-card { display: flex; flex-direction: column; }
  :host([panel]) .guide { flex: 1 1 0; min-height: 200px; }
  .content { position: relative; }
  .hours, .row { display: flex; }
  .hours { position: sticky; top: 0; z-index: 4; height: 32px; background: var(--card-background-color); }
  .corner, .channel { position: sticky; left: 0; flex: none; box-sizing: border-box;
    width: var(--channel-width); background: var(--card-background-color);
    border-right: 1px solid var(--divider-color); }
  .corner { z-index: 1; display: flex; align-items: center; padding-left: 12px;
    line-height: 1.2; font-size: 12px; color: var(--secondary-text-color); }
  .track { position: relative; flex: none; overflow: clip; }
  .hour { position: absolute; top: 0; height: 100%; padding-left: 6px; line-height: 32px;
    font-size: 12px; color: var(--secondary-text-color); border-left: 1px solid var(--divider-color); }
  .row { height: 64px; border-top: 1px solid var(--divider-color); }
  .channel { z-index: 3; display: flex; align-items: center; gap: 8px; padding: 4px 8px; }
  .channel img { flex: none; width: 44px; height: 40px; object-fit: contain; }
  .channel img:not([src]) { display: none; }
  .channel span { overflow: hidden; font-size: 13px; font-weight: 500; overflow-wrap: anywhere;
    display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
  .narrow .corner { padding-left: 6px; font-size: 11px; }
  .narrow .channel { justify-content: center; }
  .narrow .channel img[src] + span { display: none; }
  .program { position: absolute; top: 3px; bottom: 3px; box-sizing: border-box; overflow: clip;
    padding: 6px 8px; border: 0; border-left: 4px solid var(--accent); border-radius: 6px;
    background: var(--secondary-background-color); text-align: left; }
  .program:hover { filter: brightness(0.95); }
  .program.past { opacity: 0.55; }
  .program.live { background: color-mix(in srgb, var(--accent) 24%, var(--card-background-color)); }
  /* Keep the title readable when the start of the program is scrolled out.
     The parents use "clip": "hidden" would make them the sticky container. */
  .program > .text { position: sticky; left: calc(var(--channel-width) + 8px); width: fit-content; max-width: 100%; }
  .program b, .program small { display: block; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .program b { font-size: 14px; font-weight: 500; }
  .program small { margin-top: 2px; font-size: 12px; color: var(--secondary-text-color); }
  /* In the corner, to stay visible on the shortest programs */
  .marks { position: absolute; top: 4px; right: 0; display: flex; color: var(--primary-color); }
  .marks ha-icon { --mdc-icon-size: 14px; display: flex; }
  .marks .recording { color: var(--error-color); }
  .program.past .marks { display: none; }
  .program:not(.past) b { padding-right: calc(var(--marks) * 12px); }
  .now { position: absolute; top: 32px; bottom: 0; z-index: 2; width: 2px;
    background: var(--error-color); pointer-events: none; }
  dialog { box-sizing: border-box; width: min(480px, calc(100vw - 32px)); max-height: 80vh; overflow: auto;
    padding: 20px; border: 0; border-top: 6px solid var(--accent); border-radius: 12px;
    color: var(--primary-text-color); background: var(--card-background-color); }
  dialog::backdrop { background: rgb(0 0 0 / 50%); }
  dialog h3 { margin: 0 0 4px; font-size: 20px; font-weight: 500; }
  dialog p { margin: 8px 0; line-height: 1.5; }
  dialog .meta { color: var(--secondary-text-color); font-size: 14px; }
  .actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; margin-top: 16px; }
  .actions button { display: flex; align-items: center; gap: 6px; min-height: 36px; padding: 0 16px;
    border: 1px solid var(--divider-color); border-radius: 18px; background: none; }
  .actions button[hidden] { display: none; }
  .actions button:disabled { opacity: 0.5; cursor: default; }
  .actions button[aria-pressed="true"] { border-color: var(--primary-color); color: var(--primary-color); }
  .actions .close { border: 0; color: var(--text-primary-color); background: var(--primary-color); }
  .actions ha-icon { --mdc-icon-size: 18px; }
  .failure { color: var(--error-color); }
  .failure:empty { display: none; }
`;

class ProgrammeTvCard extends HTMLElement {
  #hass;
  #config = {};
  #channels = [];
  #start = 0;
  #end = 0;
  #logos = new Map();
  #timers = [];
  #retry;
  #positioned = false;
  #loading = false;
  #ui;

  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    const labels = labelsFor(
      document.querySelector("home-assistant")?.hass?.language,
    );
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        { name: "channels", selector: { text: { multiple: true } } },
        {
          name: "max_height",
          selector: { number: { min: 200, max: 2000, step: 10, mode: "box" } },
        },
      ],
      computeLabel: ({ name }) =>
        ({
          title: labels.heading,
          channels: labels.channels,
          max_height: labels.height,
        })[name],
    };
  }

  setConfig(config) {
    if (config.channels != null && !Array.isArray(config.channels)) {
      throw new Error("channels must be a list");
    }
    const reload =
      JSON.stringify(config.channels) !== JSON.stringify(this.#config.channels);
    this.#config = config;
    if (this.#ui) {
      this.#applyConfig();
      if (reload) this.#load();
    }
  }

  set hass(hass) {
    const first = !this.#hass;
    this.#hass = hass;
    if (first) {
      this.#build();
      if (this.isConnected) this.#startTimers();
    }
  }

  /** Set by Home Assistant: "panel" when the card is alone in its view. */
  set layout(layout) {
    this.toggleAttribute("panel", layout === "panel");
    if (this.#ui) this.#applyConfig();
  }

  connectedCallback() {
    if (this.#hass) this.#startTimers();
  }

  disconnectedCallback() {
    this.#timers.forEach(clearInterval);
    clearTimeout(this.#retry);
    this.#timers = [];
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: "full", min_columns: 6 };
  }

  get #labels() {
    return labelsFor(this.#hass?.language);
  }

  get #channelWidth() {
    return this.clientWidth && this.clientWidth < 500 ? 64 : 156;
  }

  #startTimers() {
    if (this.#timers.length) return;
    this.#load();
    this.#timers = [
      setInterval(() => this.#load(), REFRESH_INTERVAL),
      setInterval(() => this.#updateClock(), CLOCK_INTERVAL),
    ];
  }

  #format(time, options) {
    const { locale, config, language } = this.#hass;
    return new Intl.DateTimeFormat(language, {
      ...options,
      timeZone: locale?.time_zone === "server" ? config.time_zone : undefined,
    }).format(time);
  }

  #time(time) {
    return this.#format(time, { hour: "2-digit", minute: "2-digit" });
  }

  #build() {
    const labels = this.#labels;
    const button = (text, onclick, aria) => {
      const node = el("button", { type: "button", onclick }, text);
      if (aria) node.setAttribute("aria-label", aria);
      return node;
    };
    const page = (direction) => () =>
      this.#ui.guide.scrollBy({
        left: direction * 120 * PX_PER_MINUTE,
        behavior: "smooth",
      });

    const ui = {
      title: el("h2"),
      message: el(
        "div",
        { className: "message", role: "status" },
        labels.loading,
      ),
      content: el("div", { className: "content" }),
      guide: el("div", { className: "guide", hidden: true }),
      dialog: el("dialog"),
    };
    ui.guide.append(ui.content);
    ui.guide.addEventListener("scroll", () => this.#updateDay(), {
      passive: true,
    });
    // A click on the dialog itself, not on its content, is on the backdrop
    ui.dialog.addEventListener("click", (event) => {
      if (event.target !== ui.dialog) return;
      const box = ui.dialog.getBoundingClientRect();
      const inside =
        event.clientX >= box.left &&
        event.clientX <= box.right &&
        event.clientY >= box.top &&
        event.clientY <= box.bottom;
      if (!inside) ui.dialog.close();
    });
    this.#ui = ui;

    const nav = el(
      "div",
      { className: "nav" },
      button("‹", page(-1), labels.earlier),
      button(labels.now, () => this.#scrollTo(Date.now(), "smooth")),
      button(labels.tonight, () => this.#scrollTo(this.#tonight(), "smooth")),
      button("›", page(1), labels.later),
    );
    this.attachShadow({ mode: "open" }).append(
      el("style", {}, STYLE),
      el("ha-card", {}, el("header", {}, ui.title, nav), ui.message, ui.guide),
      ui.dialog,
    );
    this.#applyConfig();
  }

  #applyConfig() {
    this.#ui.title.textContent = this.#config.title || this.#labels.title;
    const maxHeight =
      Number(this.#config.max_height) ||
      (this.hasAttribute("panel") ? 0 : DEFAULT_MAX_HEIGHT);
    this.#ui.guide.style.maxHeight = maxHeight ? `${maxHeight}px` : "";
  }

  async #load() {
    if (this.#loading) return;
    this.#loading = true;
    clearTimeout(this.#retry);
    const start = Math.floor((Date.now() - HOUR) / SLOT) * SLOT;
    const data = {
      start: new Date(start).toISOString(),
      end: new Date(start + MAX_PERIOD).toISOString(),
    };
    if (this.#config.channels?.length) data.channels = this.#config.channels;

    try {
      const { response } = await this.#hass.callService(
        DOMAIN,
        "get_programs",
        data,
        undefined,
        false,
        true,
      );
      this.#channels = response.channels.map((channel) => ({
        ...channel,
        programs: channel.programs.map((program) => ({
          ...program,
          start: Date.parse(program.start),
          end: Date.parse(program.end),
        })),
      }));
      const ends = this.#channels.flatMap(({ programs }) =>
        programs.map(({ end }) => end),
      );
      const previousStart = this.#start;
      this.#start = start;
      this.#end = Math.min(
        start + MAX_PERIOD,
        ends.reduce((latest, end) => Math.max(latest, end), start),
      );
      this.#render(previousStart);
      this.#ui.message.textContent = ends.length ? "" : this.#labels.empty;
    } catch (error) {
      // Keep showing the guide already loaded, if any. Otherwise Home Assistant
      // is probably starting: do not wait for the next refresh.
      if (!this.#channels.length) {
        if (this.isConnected) {
          this.#retry = setTimeout(() => this.#load(), RETRY_DELAY);
        }
        this.#ui.message.textContent = `${this.#labels.error} : ${error.message ?? error}`;
      }
    } finally {
      this.#loading = false;
    }
  }

  #x(time) {
    return ((time - this.#start) / MINUTE) * PX_PER_MINUTE;
  }

  #render(previousStart) {
    const { guide, content } = this.#ui;
    const { scrollLeft } = guide;
    guide.hidden = this.#end <= this.#start;
    if (guide.hidden) return;

    const channelWidth = this.#channelWidth;
    const width = `${this.#x(this.#end)}px`;
    content.style.width = `${this.#x(this.#end) + channelWidth}px`;
    guide.classList.toggle("narrow", channelWidth < 100);
    guide.style.setProperty("--channel-width", `${channelWidth}px`);

    const hours = el("div", { className: "track" });
    hours.style.width = width;
    for (let time = this.#start; time < this.#end; time += SLOT) {
      const hour = el("div", { className: "hour" }, this.#time(time));
      hour.style.left = `${this.#x(time)}px`;
      hours.append(hour);
    }

    this.#ui.day = el("div", { className: "corner" });
    this.#ui.now = el("div", { className: "now" });
    content.replaceChildren(
      el("div", { className: "hours" }, this.#ui.day, hours),
      ...this.#channels.map((channel) => this.#renderChannel(channel, width)),
      this.#ui.now,
    );
    this.#updateClock();

    if (this.#positioned) {
      // The time axis moved: stay on the same programs
      guide.scrollLeft =
        scrollLeft - ((this.#start - previousStart) / MINUTE) * PX_PER_MINUTE;
    } else {
      this.#positioned = true;
      this.#scrollTo(Date.now(), "instant");
    }
    this.#updateDay();
  }

  #renderChannel(channel, width) {
    const logo = el("img", { alt: "" });
    this.#loadLogo(channel.id, logo);
    const track = el("div", { className: "track" });
    track.style.width = width;
    for (const program of channel.programs) {
      const start = Math.max(program.start, this.#start);
      const end = Math.min(program.end, this.#end);
      if (end <= start) continue;
      const time = `${this.#time(program.start)} – ${this.#time(program.end)}`;
      const reminded = program.reminder || program.followed;
      const node = el(
        "button",
        {
          type: "button",
          className: "program",
          title: [
            program.title,
            time,
            reminded && program.start > Date.now() && this.#labels.reminded,
            program.recording &&
              program.start > Date.now() &&
              this.#labels.recorded,
          ]
            .filter(Boolean)
            .join("\n"),
          onclick: () => this.#showProgram(channel, program),
        },
        el(
          "div",
          { className: "text" },
          el("b", {}, program.title),
          el("small", {}, [time, program.subtitle].filter(Boolean).join(" · ")),
        ),
        el(
          "div",
          { className: "marks" },
          program.recording
            ? el("ha-icon", {
                icon: "mdi:record-circle",
                className: "recording",
              })
            : null,
          reminded ? el("ha-icon", { icon: "mdi:bell" }) : null,
        ),
      );
      node.style.left = `${this.#x(start)}px`;
      node.style.width = `${this.#x(end) - this.#x(start) - 2}px`;
      node.style.setProperty("--accent", categoryColor(program.category));
      node.style.setProperty(
        "--marks",
        Number(Boolean(program.recording)) + Number(Boolean(reminded)),
      );
      node.dataset.start = program.start;
      node.dataset.end = program.end;
      track.append(node);
    }
    return el(
      "div",
      { className: "row" },
      el(
        "div",
        { className: "channel", title: channel.name },
        logo,
        el("span", {}, channel.name),
      ),
      track,
    );
  }

  /** The logos need the authentication of Home Assistant: no plain URL. */
  async #loadLogo(channelId, image) {
    if (!this.#logos.has(channelId)) {
      this.#logos.set(
        channelId,
        this.#hass
          .fetchWithAuth(`/api/${DOMAIN}/logo/${encodeURIComponent(channelId)}`)
          .then(async (response) =>
            response.ok ? URL.createObjectURL(await response.blob()) : null,
          )
          .catch(() => null),
      );
    }
    const url = await this.#logos.get(channelId);
    if (url) image.src = url;
    else this.#logos.delete(channelId); // try again at the next refresh
  }

  #updateClock() {
    if (!this.#ui?.now) return;
    const now = Date.now();
    this.#ui.now.style.left = `${this.#x(now) + this.#channelWidth}px`;
    for (const node of this.#ui.content.querySelectorAll(".program")) {
      const { start, end } = node.dataset;
      node.classList.toggle("past", end <= now);
      node.classList.toggle("live", start <= now && now < end);
    }
  }

  #updateDay() {
    if (!this.#ui.day) return;
    const time =
      this.#start + (this.#ui.guide.scrollLeft / PX_PER_MINUTE) * MINUTE;
    this.#ui.day.textContent = this.#format(time, {
      weekday: "short",
      day: "numeric",
      month: "short",
    });
  }

  /** Scroll to a time, with a little of what comes before. */
  #scrollTo(time, behavior) {
    this.#ui.guide.scrollTo({
      left: this.#x(time) - 15 * PX_PER_MINUTE,
      behavior,
    });
  }

  /** Return the time of the evening programs (20:30 in the displayed zone). */
  #tonight() {
    for (let time = this.#start; time < this.#end; time += SLOT) {
      const clock = new Intl.DateTimeFormat("en-GB", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone:
          this.#hass.locale?.time_zone === "server"
            ? this.#hass.config.time_zone
            : undefined,
      }).format(time);
      if (clock === "20:30") return time;
    }
    return Date.now();
  }

  #showProgram(channel, program) {
    const labels = this.#labels;
    const { dialog } = this.#ui;
    const episode = [
      program.season && `${labels.season} ${program.season}`,
      program.episode && `${labels.episode} ${program.episode}`,
    ]
      .filter(Boolean)
      .join(", ");
    const meta = [
      channel.name,
      `${this.#format(program.start, { weekday: "long" })} ${this.#time(program.start)} – ${this.#time(program.end)}`,
      program.category,
      episode,
    ]
      .filter(Boolean)
      .join(" · ");

    dialog.style.setProperty("--accent", categoryColor(program.category));
    dialog.replaceChildren(
      el("h3", {}, program.title),
      program.subtitle ? el("div", {}, program.subtitle) : "",
      el("p", { className: "meta" }, meta),
      program.description ? el("p", {}, program.description) : "",
      ...this.#programActions(channel, program),
    );
    dialog.showModal();
  }

  /** Buttons of the details: recording, reminder of the broadcast or the show. */
  #programActions(channel, program) {
    const labels = this.#labels;
    const failure = el("p", { className: "failure", role: "alert" });
    const icons = [el("ha-icon"), el("ha-icon"), el("ha-icon")];
    const texts = [el("span"), el("span"), el("span")];
    const remind = el("button", { type: "button" }, icons[0], texts[0]);
    const follow = el("button", { type: "button" }, icons[1], texts[1]);
    const record = el("button", { type: "button" }, icons[2], texts[2]);
    const buttons = [record, remind, follow];

    const update = () => {
      // Following the show already covers this broadcast
      remind.hidden = program.followed || program.start <= Date.now();
      remind.setAttribute("aria-pressed", String(Boolean(program.reminder)));
      icons[0].icon = program.reminder ? "mdi:bell-off" : "mdi:bell";
      texts[0].textContent = program.reminder ? labels.unremind : labels.remind;
      follow.setAttribute("aria-pressed", String(Boolean(program.followed)));
      icons[1].icon = program.followed ? "mdi:bell-minus" : "mdi:bell-plus";
      texts[1].textContent = program.followed ? labels.unfollow : labels.follow;
      // null when the recording is not enabled in the options
      record.hidden = program.recording == null || program.start <= Date.now();
      record.setAttribute("aria-pressed", String(Boolean(program.recording)));
      icons[2].icon = program.recording
        ? "mdi:close-circle"
        : "mdi:record-circle";
      texts[2].textContent = program.recording
        ? labels.unrecord
        : labels.record;
    };
    const call = async (service, data, key, same) => {
      const enabled = !program[key];
      failure.textContent = "";
      for (const button of buttons) button.disabled = true;
      try {
        await this.#hass.callService(
          DOMAIN,
          service,
          { channel: channel.id, ...data, enabled },
          undefined,
          false,
        );
        program[key] = enabled;
        // The guide may have been reloaded since the dialog was opened
        for (const { id, programs } of this.#channels) {
          if (id !== channel.id) continue;
          for (const other of programs.filter(same)) other[key] = enabled;
        }
        this.#render(this.#start);
      } catch (error) {
        failure.textContent = `${labels.failed} : ${error.message ?? error}`;
      } finally {
        for (const button of buttons) button.disabled = false;
        update();
      }
    };
    const callBroadcast = (service, key) =>
      call(
        service,
        { start: new Date(program.start).toISOString() },
        key,
        ({ start }) => start === program.start,
      );
    record.onclick = () => callBroadcast("set_recording", "recording");
    remind.onclick = () => callBroadcast("set_reminder", "reminder");
    follow.onclick = () =>
      call(
        "follow_show",
        { title: program.title },
        "followed",
        ({ title }) => showKey(title) === showKey(program.title),
      );
    update();

    const close = el(
      "button",
      {
        type: "button",
        className: "close",
        onclick: () => this.#ui.dialog.close(),
      },
      labels.close,
    );
    return [failure, el("div", { className: "actions" }, ...buttons, close)];
  }
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, ProgrammeTvCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TYPE,
    name: "Programme TV",
    description: "Grille des programmes TV de la Freebox",
    preview: true,
  });
}
