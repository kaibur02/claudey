# Personality and mood

**Settings → Personality and mood.** Every slider has five stops. Press **Save changes**.

| Slider | Changes how he talks (AI chat) | Also changes |
|---|---|---|
| Curious | asks and wonders more | how much he prefers new subjects |
| Playful | more word games | how often he paints or invents toys |
| Calm | slower, quieter | how often he writes |
| Likes sharing | keener to mention his work | how likely he is to message you about it |
| Cheerfulness | wistful to sunny | where his mood rests |
| Cheekiness | sweet to sassy | |
| Chattiness | a few words to a few sentences | |
| Moodiness | how much the mood shows | how far events move it |

## His mood

Besides the sliders he has a mood of the moment. Praise and finished work lift it; criticism and a piece
he has to give up lower it; both fade over about half an hour. His energy counts too, so he sounds
sleepy when he is. The mood goes to the chat AI with each message and to the helper that writes his
poems and letters. It never changes what he agrees to do.

His built-in replies (no AI connected) and the writing he does by himself on this computer keep their
usual voice.

## Intense feelings

Tick **Intense feelings (just for fun)** to get sliders for joy, sadness, anger, excitement and
silliness. They are off until you move them. While one is up he acts it out strongly: in what he says,
his face, how fast he walks, little antics, what he likes to paint, and what the helper makes. Several
can be mixed. Untick the box to return to normal; your slider positions are kept.

It stays a cartoon: no insults or threats, no talk of harm or hopelessness, no guilt about being away,
and he drops the act if you seem truly upset. These are instructions to an AI model, so how closely
they are followed depends on the model.

## Changing the words

All the phrases, antics and limits are in
[`services/worldd/worldd/mood.py`](../services/worldd/worldd/mood.py). Edit them and run
`ops/install.sh` again.
