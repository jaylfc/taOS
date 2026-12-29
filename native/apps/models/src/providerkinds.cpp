// SPDX-License-Identifier: AGPL-3.0-or-later
// Names and default addresses are those of desktop/src/apps/ProvidersApp.tsx.
#include "providerkinds.h"

#include <QCoreApplication>
#include <QHash>

using namespace Qt::StringLiterals;

namespace Taos::Apps::kinds {

namespace {

struct Kind {
    const char16_t *label, *url, *logo, *letter, *hue;
};

const QHash<QString, Kind> &table()
{
    static const QHash<QString, Kind> t{
        {u"openrouter"_s, {u"OpenRouter", u"https://openrouter.ai/api/v1", u"", u"OR", u"purple"}},
        {u"openai"_s, {u"OpenAI", u"https://api.openai.com/v1", u"openai", u"O", u"grey"}},
        {u"anthropic"_s, {u"Anthropic", u"https://api.anthropic.com/v1", u"", u"A", u"brown"}},
        {u"deepseek"_s, {u"DeepSeek", u"https://api.deepseek.com", u"deepseek", u"D", u"blue"}},
        {u"kilocode"_s, {u"Kilo", u"https://api.kilo.ai/api/gateway", u"", u"K", u"orange"}},
        {u"nous"_s, {u"Nous Portal", u"https://inference-api.nousresearch.com/v1", u"", u"N", u"teal"}},
        {u"openai-compatible"_s, {u"Another online service", u"", u"", u"", u"grey"}},
        {u"ollama"_s, {u"Ollama", u"http://localhost:11434", u"ollama", u"O", u"grey"}},
        {u"rkllama"_s, {u"RKLlama", u"http://localhost:7833", u"", u"", u"grey"}},
        {u"llama-cpp"_s, {u"llama.cpp", u"http://localhost:8080", u"", u"", u"grey"}},
        {u"vllm"_s, {u"vLLM", u"http://localhost:8000", u"", u"", u"grey"}},
        {u"exo"_s, {u"Exo", u"", u"", u"", u"grey"}},
        {u"mlx"_s, {u"MLX", u"", u"", u"", u"grey"}},
        {u"sd-cpp"_s, {u"Stable Diffusion", u"", u"", u"", u"grey"}},
    };
    return t;
}

QString text(const char16_t *s) { return QString::fromUtf16(s); }

} // namespace

QString label(const QString &type)
{
    const auto it = table().find(type);
    if (it != table().end())
        return text(it->label);
    QString plain = type;
    plain.replace(u'-', u' ').replace(u'_', u' ');
    if (!plain.isEmpty())
        plain[0] = plain[0].toUpper();
    return plain;
}

QString defaultUrl(const QString &type)
{
    const auto it = table().find(type);
    return it == table().end() ? QString() : text(it->url);
}

QString blurb(const QString &type)
{
    const auto tr = [](const char *s) { return QCoreApplication::translate("ProviderKinds", s); };
    if (type == u"openrouter"_s) return tr("Hundreds of models, one key");
    if (type == u"openai"_s) return tr("GPT models");
    if (type == u"anthropic"_s) return tr("Claude models");
    if (type == u"deepseek"_s) return tr("DeepSeek models");
    if (type == u"kilocode"_s) return tr("Many models, one key");
    if (type == u"nous"_s) return tr("Hermes models");
    return tr("Online service");
}

bool isCloud(const QString &type)
{
    static const QStringList cloud{u"openrouter"_s, u"openai"_s, u"anthropic"_s, u"deepseek"_s,
                                   u"kilocode"_s, u"nous"_s, u"openai-compatible"_s};
    return cloud.contains(type);
}

QVariantMap mark(const QString &type)
{
    const auto it = table().find(type);
    if (it == table().end())
        return {{u"logo"_s, QString()}, {u"letter"_s, label(type).left(1)}, {u"hue"_s, u"grey"_s}};
    return {{u"logo"_s, text(it->logo)}, {u"letter"_s, text(it->letter)}, {u"hue"_s, text(it->hue)}};
}

QString shortUrl(const QString &url)
{
    QString s = url;
    const qsizetype scheme = s.indexOf(u"://"_s);
    if (scheme >= 0)
        s = s.mid(scheme + 3);
    while (s.endsWith(u'/'))
        s.chop(1);
    return s;
}

} // namespace Taos::Apps::kinds
