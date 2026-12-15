# Enable Powerlevel10k instant prompt. Should stay close to the top of ~/.zshrc.
if [[ -r "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh" ]]; then
  source "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh"
fi

# Path to Oh-My-Zsh
export ZSH="$HOME/.oh-my-zsh"
ZSH_THEME="powerlevel10k/powerlevel10k"

plugins=(
  alias-finder
  copypath
  colored-man-pages
  git
  sudo
  zsh-autosuggestions
  zsh-syntax-highlighting
)

[[ -r "$ZSH/oh-my-zsh.sh" ]] && source "$ZSH/oh-my-zsh.sh"
[[ -r "$HOME/.p10k.zsh" ]] && source "$HOME/.p10k.zsh"

# Shell options
setopt INC_APPEND_HISTORY
setopt no_nomatch
setopt rm_star_silent
export ZSH_AUTOSUGGEST_STRATEGY=(history completion)

# Standard user PATHs (cross-platform)
export PATH="$HOME/.local/bin:$HOME/bin:$HOME/.npm-global/bin:$PATH"
[[ -d "$HOME/.cargo/bin" ]] && export PATH="$HOME/.cargo/bin:$PATH"
[[ -d "$HOME/.local/go/bin" ]] && export PATH="$HOME/.local/go/bin:$HOME/go/bin:$PATH"
[[ -d "/usr/local/go/bin" ]] && export PATH="/usr/local/go/bin:$HOME/go/bin:$PATH"
[[ -d "$HOME/.local/node/bin" ]] && export PATH="$HOME/.local/node/bin:$PATH"
[[ -d "/opt/homebrew/bin" ]] && export PATH="/opt/homebrew/bin:$PATH"

# Copy current directory name to clipboard (cross-platform: macOS / Wayland / X11)
copydirname() {
  local name="${PWD##*/}"
  if command -v pbcopy >/dev/null 2>&1; then
    printf '%s' "$name" | pbcopy
  elif command -v wl-copy >/dev/null 2>&1 && [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
    printf '%s' "$name" | wl-copy
  elif command -v xclip >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
    printf '%s' "$name" | xclip -selection clipboard
  elif command -v xsel >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
    printf '%s' "$name" | xsel --clipboard --input
  else
    printf '%s\n' "$name"
  fi
}

# >>> modern-cli-beautify >>>
if command -v eza >/dev/null 2>&1; then
  alias ls='eza --icons=auto --group-directories-first'
  alias ll='eza -lh --icons=auto --git --group-directories-first'
  alias la='eza -lah --icons=auto --git --group-directories-first'
  alias lt='eza --tree --level=2 --icons=auto --group-directories-first'
fi

if command -v bat >/dev/null 2>&1; then
  alias catp='bat --paging=never'
elif command -v batcat >/dev/null 2>&1; then
  alias bat='batcat'
  alias catp='batcat --paging=never'
fi

if command -v fzf >/dev/null 2>&1; then
  export FZF_DEFAULT_OPTS="\
--height=60% --layout=reverse --border=rounded --margin=1 --padding=1 \
--color=bg+:#313244,bg:#1e1e2e,spinner:#f5e0dc,hl:#f38ba8 \
--color=fg:#cdd6f4,header:#f38ba8,info:#cba6f7,pointer:#f5e0dc \
--color=marker:#b4befe,fg+:#cdd6f4,prompt:#cba6f7,hl+:#f38ba8 \
--color=selected-bg:#45475a,border:#6c7086,label:#cdd6f4"

  if command -v fd >/dev/null 2>&1; then
    export FZF_DEFAULT_COMMAND='fd --type f --hidden --follow --exclude .git'
    export FZF_CTRL_T_COMMAND="$FZF_DEFAULT_COMMAND"
    export FZF_ALT_C_COMMAND='fd --type d --hidden --follow --exclude .git'
  elif command -v fdfind >/dev/null 2>&1; then
    export FZF_DEFAULT_COMMAND='fdfind --type f --hidden --follow --exclude .git'
    export FZF_CTRL_T_COMMAND="$FZF_DEFAULT_COMMAND"
    export FZF_ALT_C_COMMAND='fdfind --type d --hidden --follow --exclude .git'
  fi

  if command -v bat >/dev/null 2>&1; then
    export FZF_CTRL_T_OPTS="--preview 'bat -n --color=always --line-range :300 {}'"
  elif command -v batcat >/dev/null 2>&1; then
    export FZF_CTRL_T_OPTS="--preview 'batcat -n --color=always --line-range :300 {}'"
  fi

  if command -v eza >/dev/null 2>&1; then
    export FZF_ALT_C_OPTS="--preview 'eza --tree --level=2 --icons=always --color=always {}'"
  fi

  if fzf --zsh >/dev/null 2>&1; then
    source <(fzf --zsh)
  fi
fi

if command -v zoxide >/dev/null 2>&1; then
  unalias z 2>/dev/null || true
  eval "$(zoxide init zsh)"
fi
# <<< modern-cli-beautify <<<

# Machine-local overrides (work env vars, proxies, CUDA/ROS/Go paths — never committed to git)
[[ -r "$HOME/.zshrc.local" ]] && source "$HOME/.zshrc.local"
