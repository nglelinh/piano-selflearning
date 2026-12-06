module Jekyll
  class LanguageTag < Liquid::Tag
    def initialize(tag_name, lang, tokens)
      super
      @lang = lang.strip
    end

    def render(context)
      site = context.registers[:site]
      page = context.registers[:page]
      
      current_lang = page['lang'] || site.config['default_lang']
      
      if current_lang == @lang
        return "active"
      else
        return ""
      end
    end
  end

  class TranslateTag < Liquid::Tag
    def initialize(tag_name, key, tokens)
      super
      @key = key.strip
    end

    def render(context)
      site = context.registers[:site]
      page = context.registers[:page]
      
      current_lang = page['lang'] || site.config['default_lang']
      
      if site.config['t'] && site.config['t'][current_lang] && site.config['t'][current_lang][@key]
        return site.config['t'][current_lang][@key]
      else
        return @key
      end
    end
  end

end

Liquid::Template.register_tag('lang', Jekyll::LanguageTag)
Liquid::Template.register_tag('t', Jekyll::TranslateTag)
