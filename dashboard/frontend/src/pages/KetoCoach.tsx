import React, { useState, useEffect, useRef } from 'react';
import { Send, Heart, Loader2 } from 'lucide-react';

interface Message {
  role: 'user' | 'assistant' | 'system';
  content: string;
  phase?: string;
}

const KetoCoach: React.FC = () => {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [currentPhase, setCurrentPhase] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Auto-scroll to bottom
  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  // Load greeting on mount
  useEffect(() => {
    const loadGreeting = async () => {
      try {
        const response = await fetch('/api/keto-coach/greeting', {
          credentials: 'include'
        });
        
        if (!response.ok) {
          throw new Error('Failed to load greeting');
        }
        
        const data = await response.json();
        setMessages([{
          role: 'system',
          content: data.greeting
        }]);
      } catch (error) {
        console.error('Failed to load greeting:', error);
        setMessages([{
          role: 'system',
          content: '¡Hola! Soy tu Coach de Keto del Método DIOSA. ¿Cómo puedo ayudarte hoy?'
        }]);
      }
    };
    
    loadGreeting();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    
    if (!input.trim() || isLoading) return;
    
    const userMessage = input.trim();
    setInput('');
    setIsLoading(true);
    
    // Add user message
    setMessages(prev => [...prev, { role: 'user', content: userMessage }]);
    
    // Prepare assistant message placeholder
    let assistantMessage = '';
    let detectedPhase: string | null = null;
    
    try {
      const response = await fetch('/api/keto-coach/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        credentials: 'include',
        body: JSON.stringify({
          message: userMessage,
          conversation_id: conversationId
        })
      });
      
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      
      const reader = response.body?.getReader();
      const decoder = new TextDecoder();
      
      if (!reader) {
        throw new Error('No response reader');
      }
      
      // Add empty assistant message that we'll update
      setMessages(prev => [...prev, { role: 'assistant', content: '' }]);
      
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        
        const chunk = decoder.decode(value);
        const lines = chunk.split('\n');
        
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const dataStr = line.substring(6);
            try {
              const data = JSON.parse(dataStr);
              
              if (data.phase) {
                detectedPhase = data.phase;
                setCurrentPhase(data.phase);
              }
              
              if (data.chunk) {
                assistantMessage += data.chunk;
                // Update the last message (assistant) with accumulated content
                setMessages(prev => {
                  const updated = [...prev];
                  updated[updated.length - 1] = {
                    role: 'assistant',
                    content: assistantMessage,
                    phase: detectedPhase || undefined
                  };
                  return updated;
                });
              }
              
              if (data.done && data.conversation_id) {
                setConversationId(data.conversation_id);
              }
              
              if (data.error) {
                throw new Error(data.error);
              }
            } catch (parseError) {
              console.error('Failed to parse SSE data:', parseError);
            }
          }
        }
      }
      
    } catch (error) {
      console.error('Chat error:', error);
      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: 'Lo siento, hubo un error al procesar tu mensaje. Por favor intenta de nuevo.'
        }
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  const getPhaseColor = (phase: string) => {
    switch (phase) {
      case 'Regular':
        return 'bg-green-500/20 text-green-700 border-green-500/30';
      case 'Reparar':
        return 'bg-orange-500/20 text-orange-700 border-orange-500/30';
      case 'Optimizar':
        return 'bg-purple-500/20 text-purple-700 border-purple-500/30';
      default:
        return 'bg-gray-500/20 text-gray-700 border-gray-500/30';
    }
  };

  return (
    <div className="flex flex-col h-full bg-gradient-to-br from-purple-50 via-pink-50 to-orange-50">
      {/* Header */}
      <div className="flex-shrink-0 bg-white/80 backdrop-blur-sm border-b border-purple-200 px-6 py-4">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-gradient-to-br from-purple-500 to-pink-500 rounded-lg">
            <Heart className="w-6 h-6 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-bold bg-gradient-to-r from-purple-600 to-pink-600 bg-clip-text text-transparent">
              Coach de Keto DIOSA
            </h1>
            <p className="text-sm text-gray-600">
              Nutrición cetogénica para mujeres 40+
            </p>
          </div>
          {currentPhase && (
            <div className={`ml-auto px-3 py-1 rounded-full text-xs font-semibold border ${getPhaseColor(currentPhase)}`}>
              Fase: {currentPhase}
            </div>
          )}
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {messages.map((msg, idx) => (
          <div
            key={idx}
            className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            <div
              className={`max-w-3xl px-4 py-3 rounded-2xl ${
                msg.role === 'user'
                  ? 'bg-gradient-to-r from-purple-500 to-pink-500 text-white'
                  : msg.role === 'system'
                  ? 'bg-gradient-to-r from-orange-100 to-pink-100 text-gray-800 border border-orange-200'
                  : 'bg-white text-gray-800 shadow-sm border border-purple-100'
              }`}
            >
              {msg.phase && (
                <div className={`inline-block mb-2 px-2 py-0.5 rounded-full text-xs font-semibold border ${getPhaseColor(msg.phase)}`}>
                  {msg.phase}
                </div>
              )}
              <div
                className="prose prose-sm max-w-none"
                style={{
                  color: msg.role === 'user' ? 'white' : 'inherit'
                }}
                dangerouslySetInnerHTML={{
                  __html: msg.content
                    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
                    .replace(/\n/g, '<br />')
                }}
              />
            </div>
          </div>
        ))}
        
        {isLoading && (
          <div className="flex justify-start">
            <div className="bg-white px-4 py-3 rounded-2xl shadow-sm border border-purple-100">
              <Loader2 className="w-5 h-5 text-purple-500 animate-spin" />
            </div>
          </div>
        )}
        
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div className="flex-shrink-0 bg-white/80 backdrop-blur-sm border-t border-purple-200 px-6 py-4">
        <form onSubmit={handleSubmit} className="flex gap-3">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Escribe tu pregunta o cuéntame sobre tu progreso..."
            className="flex-1 px-4 py-3 border border-purple-200 rounded-2xl resize-none focus:outline-none focus:ring-2 focus:ring-purple-500 focus:border-transparent bg-white"
            rows={3}
            disabled={isLoading}
          />
          <button
            type="submit"
            disabled={isLoading || !input.trim()}
            className="px-6 py-3 bg-gradient-to-r from-purple-500 to-pink-500 text-white rounded-2xl hover:from-purple-600 hover:to-pink-600 disabled:opacity-50 disabled:cursor-not-allowed transition-all duration-200 shadow-lg hover:shadow-xl"
          >
            <Send className="w-5 h-5" />
          </button>
        </form>
        <p className="text-xs text-gray-500 mt-2 text-center">
          Este es coaching nutricional, no reemplazo de consultas médicas.
        </p>
      </div>
    </div>
  );
};

export default KetoCoach;
