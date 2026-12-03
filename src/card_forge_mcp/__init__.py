"""MCP para a engine de regras Card-Forge (Forge, o rules engine de MTG).

Tools expostas:

  forge_engine_status      estado da instalação (versão, cartas, formatos, IAs)
  forge_card_lookup        busca no catálogo da engine ("implementada?")
  forge_card_script        o script real da carta (como a engine implementa)
  forge_deck_check         legalidade do deck no formato pedido
  forge_deck_from_list     lista de texto -> .dck pronto para a engine
  forge_simulate_match     N partidas IA x IA entre dois decks -> win rate
  forge_simulate_tournament  torneio (Swiss/RoundRobin/Bracket) sobre N decks
"""

__version__ = "0.1.0"
